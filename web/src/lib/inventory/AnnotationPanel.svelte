<!--
@component
The form of an interface's annotation, in the box that **Edit** opens on its page (META-007,
META-011, META-013, DB-003; Appendix E.58 #10, #17).

After a save the form opens again on the saved version, and the outcome stays on the page. The
form stays on the version it opened (`OpenedForm`), while the page's facts follow the stored
annotation. An operator has the comment and the tags alone (E.56 #15).

Example: `<AnnotationPanel interfaceId={id} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { AnnotationOut } from '#lib/api/types.ts';
	import { annotationQuery } from '#lib/query/reads-inventory.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import AnnotationForm from './AnnotationForm.svelte';
	import OpenedForm from './OpenedForm.svelte';

	interface Props {
		interfaceId: string;
	}

	const { interfaceId }: Props = $props();
	const query = createQuery(() => annotationQuery(interfaceId));
	/** The page may have read the annotation some time ago: the form opens on the version of now. */
	let fresh = $state(false);
	$effect(() => {
		if (query.isFetchedAfterMount || !query.isStale) fresh = true;
	});
	const shown = $derived(pageState({ ...query, data: fresh ? query.data : undefined }));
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

<section class="card t-panel box" aria-labelledby="edit-h">
	<h2 id="edit-h">{isAdmin() ? 'Edit' : 'Edit the comment and the tags'}</h2>
	<PageStatus state={shown} label="Annotation">
		{#snippet children(a)}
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
						notesOnly={!isAdmin()}
						onSaved={(answer) => {
							open(answer);
							tell(outcome(answer));
						}}
						onReload={reload}
					/>
				{/snippet}
			</OpenedForm>
		{/snippet}
	</PageStatus>
</section>

<style>
	.box {
		margin: 0.4rem 0;
	}
	h2 {
		margin-top: 0;
	}
</style>
