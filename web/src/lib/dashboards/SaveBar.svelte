<!--
@component
The bar at the foot of the page editor: what is missing, Save, Cancel and Delete (UI-004, DB-003,
SEC-018; Appendix E.63 #12).

It stays in sight. When someone else saved the page in between, nothing that was typed is lost: the
bar offers to save it as a new page, or to reload, which shows the other version instead. When someone deleted
the page, only the new page is left.

Example: `<SaveBar {page} {id} {version} device={null} onSaved={leave} />`
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap, unwrapEmpty } from '#lib/api/client.ts';
	import { ApiFailure } from '#lib/api/errors.ts';
	import { query as qs } from '#lib/links.ts';
	import { LIMITS, toCreate, toPatch, type Draft } from './editor.ts';
	import type { PageDraft } from './page-draft.svelte.ts';

	interface Props {
		page: PageDraft;
		id: string | null;
		version: number | null;
		device: string | null;
		onSaved: (id: string) => void;
		onReload?: (() => void) | undefined;
	}

	const { page, id, version, device, onSaved, onReload }: Props = $props();
	const client = useQueryClient();
	let outcome = $state<string | null>(null);
	let conflict = $state(false);
	/** Someone deleted the page: only a new one can hold the draft. */
	let gone = $state(false);
	/** Waits for a second word before it deletes. */
	let deleting = $state(false);

	/**
	 * Report an outcome on the page and to screen readers.
	 *
	 * @param text - One sentence.
	 */
	function tell(text: string): void {
		outcome = text;
		announce(text);
	}

	/**
	 * Tell whether the page itself is gone, and not a record that one of its sections names.
	 *
	 * @param error - The refusal.
	 * @returns True for a page that someone deleted.
	 */
	const isGone = (error: ApiFailure) => error.kind === 'not_found' && error.fields.length === 0;

	/**
	 * Explain a refused write.
	 *
	 * @param error - What the request threw.
	 */
	function refused(error: unknown): void {
		if (error instanceof ApiFailure && error.kind === 'conflict' && error.code === 'conflict') {
			// 409 is also a taken name; only a stale version says it was changed by someone else.
			conflict = /changed by someone else/.test(error.message);
			tell(
				conflict
					? 'Someone changed this page since you opened it, so nothing was saved. What you typed ' +
							'is still here. Reload shows their version and drops yours.'
					: `Not saved: ${error.message}.`
			);
		} else if (id !== null && error instanceof ApiFailure && isGone(error)) {
			gone = true;
			tell('Someone deleted this page, so nothing was saved. What you typed is still here.');
		} else if (error instanceof ApiFailure) {
			// The API counts the sections from 0; people count from 1.
			const where = error.fields
				.map((f) =>
					f.field.replace(/widgets\[(\d+)\]/, (_, n: string) => `section ${Number(n) + 1}`)
				)
				.join(', ');
			tell(`Not saved: ${error.message}${where ? ` (${where})` : ''}.`);
		} else tell('Not saved: vakr-api gave no answer.');
	}

	const save = createMutation(() => ({
		mutationFn: async (asNew: boolean) => {
			const draft = $state.snapshot(page.draft) as Draft;
			if (asNew && id !== null) draft.name = `${draft.name.trim().slice(0, LIMITS.name - 6)}, mine`;
			if (id === null || asNew)
				return unwrap(api.POST('/api/v1/dashboards', { body: toCreate(draft) }));
			const path = { params: { path: { dashboard_uuid: id } } };
			const body = toPatch(draft, version ?? 1);
			return unwrap(api.PATCH('/api/v1/dashboards/{dashboard_uuid}', { ...path, body }));
		},
		onSuccess: (done: { id: string; name: string }) => {
			void client.invalidateQueries({ queryKey: ['dashboards'] });
			void client.invalidateQueries({ queryKey: ['dashboard', done.id] });
			void client.invalidateQueries({ queryKey: ['dashboard-view', done.id] });
			announce(`Saved ${done.name}.`);
			onSaved(done.id);
		},
		onError: refused
	}));

	const remove = createMutation(() => ({
		mutationFn: () =>
			unwrapEmpty(
				api.DELETE('/api/v1/dashboards/{dashboard_uuid}', {
					params: { path: { dashboard_uuid: id ?? '' } }
				})
			),
		onSuccess: () => {
			void client.invalidateQueries({ queryKey: ['dashboards'] });
			announce(`Deleted ${page.name}.`);
			onSaved('');
		},
		onError: refused
	}));
</script>

<div class="bar" data-testid="save-bar">
	{#if page.problems.length > 0}
		<ul aria-label="Before saving">
			{#each page.problems as p (p)}<li>{p}</li>{/each}
		</ul>
	{/if}
	{#if outcome}<p role="status" data-testid="editor-outcome">{outcome}</p>{/if}
	<div class="line">
		<button
			type="button"
			class="t-primary"
			disabled={page.problems.length > 0 || save.isPending || conflict || gone}
			onclick={() => save.mutate(false)}
		>
			Save
		</button>
		{#if conflict || gone}
			<button type="button" onclick={() => save.mutate(true)}>Save mine as a new page</button>
		{/if}
		{#if conflict}<button type="button" onclick={onReload}>Reload the page</button>{/if}
		<button
			type="button"
			onclick={() => void goto(id && !gone ? `/dashboards/${id}${qs({ device })}` : '/dashboards')}
		>
			Cancel
		</button>
		{#if id !== null && !gone}
			<span class="end">
				{#if deleting}
					<button type="button" class="t-danger" onclick={() => remove.mutate()}>
						Yes, delete {page.name}
					</button>
					<button type="button" onclick={() => (deleting = false)}>Keep it</button>
				{:else}
					<button type="button" onclick={() => (deleting = true)}>Delete page</button>
				{/if}
			</span>
		{/if}
	</div>
</div>

<style>
	.bar {
		position: sticky;
		bottom: 0;
		z-index: 6;
		margin-top: 0.7rem;
		padding: 0.45rem 0;
		border-top: 1px solid var(--border);
		background: var(--page);
	}
	.line {
		display: flex;
		flex-wrap: wrap;
		gap: 0.5rem;
		align-items: center;
	}
	.end {
		display: inline-flex;
		gap: 0.5rem;
		margin-left: auto;
	}
	ul,
	p {
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
	ul {
		max-height: 5rem;
		padding-left: 1.2rem;
		overflow-y: auto;
		color: var(--ink-secondary);
	}
</style>
