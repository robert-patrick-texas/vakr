<!--
@component
An interface's classification in words, as a part of its page that opens (META-007, META-011,
META-013; Appendix E.58 #10).

Everyone sees the tier and where it comes from (E.42), the flags, both kinds of tag, who
manages the annotation, and whether the interface is still "not yet classified" (said in words).
`AnnotationPanel` has the form, from the same stored annotation.

Example: `<AnnotationFacts interfaceId={id} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import OpenPart from '#lib/components/OpenPart.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { tierSource } from '#lib/format/tiers.ts';
	import { annotationQuery } from '#lib/query/reads-inventory.ts';
	import { noteOf, pageState } from '#lib/state/page-state.ts';
	import SourceLink from './SourceLink.svelte';

	interface Props {
		interfaceId: string;
	}

	const { interfaceId }: Props = $props();
	const query = createQuery(() => annotationQuery(interfaceId));
	const note = $derived(noteOf(pageState(query), tierSource));
</script>

<OpenPart title="Classification" {note}>
	<PageStatus state={pageState(query)} label="Classification">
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
		{/snippet}
	</PageStatus>
</OpenPart>
