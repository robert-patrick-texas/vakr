<!--
@component
The add/edit site form (META-006, META-008, DB-003, E.37; admins only).

The fields are those of a `[[sites]]` table in `inventory.toml`, and the
API applies the file's rules to them; every problem it names is shown
beside its field. A new site is API-managed. A site the file manages is
shown read-only, each field saying which file manages it (META-008). A
change carries the version the form opened: when someone else saved in
between, the form says so and offers to reload instead of overwriting.
On a peer node the API refuses and the message names the primary
(MPOS-003). Writes carry the CSRF token and are never retried.

Example: `<SiteForm record={null} onSaved={show} />` (add) or `<SiteForm {record} onReload={refetch} onSaved={show} />`
-->
<script module lang="ts">
	import type { SiteField as Field } from './site-forms.ts';

	const LABELS: Record<Field, string> = {
		name: 'Name',
		code: 'Code',
		region: 'Region',
		time_zone: 'Time zone',
		description: 'Description'
	};
	const NOTES: Record<Field, string> = {
		name: 'Unique, retired sites included.',
		code: 'Optional, such as DAL1. Unique, in any case.',
		region: 'An existing region: its name, code or path.',
		time_zone:
			'IANA name, such as America/Chicago. Information only: times show in the master time zone.',
		description: 'Up to 4,096 characters.'
	};
</script>

<script lang="ts">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { tick } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { SiteRecordOut } from '#lib/api/types.ts';
	import { refusalOf, type Refusal } from './edit-forms.ts';
	import FormField from './FormField.svelte';
	import { SITE_FIELDS, emptySite, siteDraft, toSiteCreate, toSitePatch } from './site-forms.ts';

	interface Props {
		/** The stored site, or null to add one. */
		record: SiteRecordOut | null;
		/** Read the stored site again after a conflict. */
		onReload?: () => void;
		/** The stored record after a save; the page shows it and opens the new version. */
		onSaved: (answer: SiteRecordOut) => void;
	}

	const { record, onReload, onSaved }: Props = $props();
	// The page re-creates the form for each version it opens (`{#key}`), so these are fixed.
	// svelte-ignore state_referenced_locally
	const current = record;
	const before = current ? siteDraft(current) : emptySite();
	const draft = $state({ ...before });
	let refusal = $state<Refusal | null>(null);
	let summary: HTMLElement | null = $state(null);
	const client = useQueryClient();
	const editable = current?.editable ?? true;
	const owner = current && !current.editable ? current.managed_by_source : null;

	/**
	 * The problem or ownership note of a field.
	 *
	 * @param field - The field.
	 * @returns The message, or `null`.
	 */
	function problem(field: Field): string | null {
		return refusal?.fields[field] ?? (owner ? `Managed by ${owner}.` : null);
	}

	const save = createMutation(() => ({
		mutationFn: async () => {
			if (current === null) {
				return unwrap(api.POST('/api/v1/sites', { body: toSiteCreate(draft) }));
			}
			const path = { params: { path: { site_uuid: current.id } } };
			const body = toSitePatch(draft, before, current.version);
			return unwrap(api.PATCH('/api/v1/sites/{site_uuid}', { ...path, body }));
		},
		onSuccess: (answer: SiteRecordOut) => {
			refusal = null;
			client.setQueryData(['site-record', answer.id], answer);
			for (const key of ['catalog', 'devices', 'device']) {
				void client.invalidateQueries({ queryKey: [key] });
			}
			announce(answer.changes.length ? `Saved ${answer.name}.` : 'Nothing to change.');
			onSaved(answer);
		},
		onError: async (error: unknown) => {
			refusal = refusalOf(error, 'site');
			announce(refusal.summary);
			await tick();
			summary?.focus();
		}
	}));
</script>

<form
	class="inventory-form"
	aria-label={current ? `Edit ${current.name}` : 'Add a site'}
	onsubmit={(e) => {
		e.preventDefault();
		save.mutate();
	}}
>
	{#if owner}
		<p class="notice notice-amber" data-testid="managed-by-file">
			Managed by {owner}: change it there and run <code>vakr inventory apply</code> (META-008).
		</p>
	{/if}
	<fieldset disabled={!editable}>
		<legend class="sr-only">Site fields</legend>
		<div class="grid">
			{#each SITE_FIELDS as field (field)}
				<FormField
					id="site-{field}"
					label={LABELS[field]}
					note={NOTES[field]}
					problem={problem(field)}
				>
					{#if field === 'description'}
						<textarea
							id="site-description"
							rows="2"
							maxlength="4096"
							aria-describedby="site-description-note"
							aria-invalid={refusal?.fields[field] ? 'true' : undefined}
							bind:value={draft.description}></textarea>
					{:else}
						<input
							id="site-{field}"
							required={field === 'name'}
							maxlength="255"
							autocomplete="off"
							aria-describedby="site-{field}-note"
							aria-invalid={refusal?.fields[field] ? 'true' : undefined}
							bind:value={draft[field]}
						/>
					{/if}
				</FormField>
			{/each}
		</div>
	</fieldset>
	{#if refusal}
		<div class="notice notice-red" role="alert" tabindex="-1" bind:this={summary}>
			<strong>Not saved.</strong>
			{refusal.summary}
			{#if refusal.conflict && onReload}
				<button type="button" onclick={onReload}>Reload the site</button>
			{/if}
		</div>
	{/if}
	<div class="row">
		{#if editable}<button type="submit" disabled={save.isPending}>
				{current ? 'Save changes' : 'Add site'}
			</button>{/if}
		<a href="/sites">{current ? 'Back to sites' : 'Cancel'}</a>
	</div>
</form>

<style>
	.inventory-form fieldset {
		border: none;
		margin: 0;
		padding: 0;
	}
	.grid {
		display: grid;
		grid-template-columns: max-content minmax(12rem, 36rem);
		gap: 0.6rem 0.8rem;
		align-items: start;
		margin-bottom: var(--gap);
	}
</style>
