<!--
@component
An interface's classification on its page: what it is for, its vakr tags and description tags,
and, for admins, the annotation form (META-007, META-011, META-013).

Everyone sees the tier and where it comes from (E.42), the flags, both kinds of tag, who
manages the annotation, and whether the interface is still "not yet
classified" (said in words). Admins also get the form; after a save it
opens again on the saved version, and the outcome stays on the page. The
facts follow the stored annotation; the form stays on the version it
opened (`OpenedForm`).

Example: `<AnnotationPanel interfaceId={id} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { AnnotationOut } from '#lib/api/types.ts';
	import { tierSource } from '#lib/format/tiers.ts';
	import { annotationQuery } from '#lib/query/reads-inventory.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import AnnotationForm from './AnnotationForm.svelte';
	import OpenedForm from './OpenedForm.svelte';
	import SourceLink from './SourceLink.svelte';

	interface Props {
		interfaceId: string;
	}

	const { interfaceId }: Props = $props();
	const query = createQuery(() => annotationQuery(interfaceId));
	const shown = $derived(pageState(query));
	/** What the last save or reload did, in words. */
	let last = $state<string | null>(null);

	/**
	 * Say what happened, and put the keyboard there: the form it was on is gone (UI-011).
	 *
	 * @param said - The outcome.
	 */
	function tell(said: string): void {
		last = said;
		void focusOn('annotation-saved');
	}

	/**
	 * Say what a save changed.
	 *
	 * @param answer - The stored annotation.
	 * @returns One sentence.
	 */
	function outcome(answer: AnnotationOut): string {
		return answer.changes.length ? `Saved: ${answer.changes.join('; ')}.` : 'Nothing to change.';
	}
</script>

<section class="card t-panel" aria-labelledby="class-h">
	<h2 id="class-h">Classification</h2>
	<PageStatus state={shown} label="Classification">
		{#snippet children(a)}
			<dl class="facts" data-testid="classification">
				<dt>Interest</dt>
				<dd>{tierSource(a)}</dd>
				<dt>Flags</dt>
				<dd>
					{[
						a.sticky && 'Sticky',
						a.wan_circuit && 'WAN circuit',
						a.not_wan_circuit && 'Not a WAN circuit'
					]
						.filter(Boolean)
						.join(', ') || 'None'}
				</dd>
				<dt>WAN page</dt>
				<dd>
					{a.on_wan_page
						? a.wan_circuit
							? 'Listed (marked)'
							: 'Listed (by keyword)'
						: 'Not listed'}
				</dd>
				<dt>vakr tags</dt>
				<dd>{a.tags.join(', ') || 'None'}</dd>
				<dt>Description tags</dt>
				<dd>{a.description_tags.join(', ') || 'None'}</dd>
				<dt>Classified</dt>
				<dd>{a.classified ? 'Yes' : 'Not yet classified'}</dd>
				<dt>Managed by</dt>
				<dd>{a.editable ? 'vakr (API-managed)' : a.managed_by_source}</dd>
				{#if a.circuit_hid}
					<dt>Circuit</dt>
					<dd>
						From hirdir.
						<SourceLink kind="circuit" hid={a.circuit_hid}>Open it in hirdir</SourceLink>
					</dd>
				{/if}
			</dl>
			{#if isAdmin()}
				{#if last}
					<p
						id="annotation-saved"
						class="notice t-message t-neutral"
						role="status"
						tabindex="-1"
						data-testid="annotation-saved"
					>
						{last}
					</p>
				{/if}
				<OpenedForm
					record={a}
					read={() => query.refetch()}
					onReloaded={() => tell('This is the newest version.')}
				>
					{#snippet children(opened, reload, open)}
						<AnnotationForm
							annotation={opened}
							onSaved={(answer) => {
								open(answer);
								tell(outcome(answer));
							}}
							onReload={reload}
						/>
					{/snippet}
				</OpenedForm>
			{/if}
		{/snippet}
	</PageStatus>
</section>
