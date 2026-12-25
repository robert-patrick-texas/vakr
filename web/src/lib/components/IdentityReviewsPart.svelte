<!--
@component
The open identity reviews of one device, as a part that opens (12.4, LIFE-007; Appendix E.58 #3).

The device page and the section "Discovery" of a custom page both show it (E.63 #1).

Example: `<IdentityReviewsPart deviceId={id} />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import { createQuery } from '@tanstack/svelte-query';
	import { reviewsQuery } from '#lib/query/reads-catalog.ts';
	import { noteOf, pageState } from '#lib/state/page-state.ts';
	import Link from './Link.svelte';
	import OpenPart from './OpenPart.svelte';
	import PageStatus from './PageStatus.svelte';

	interface Props {
		deviceId: string;
	}

	const { deviceId }: Props = $props();
	const reviews = createQuery(() => reviewsQuery(deviceId, null));
	const read = $derived(pageState(reviews));
</script>

<OpenPart
	title="Identity reviews"
	note={noteOf(read, ({ items }) =>
		items.length === 0 ? 'none open' : `${items.length} waiting for an admin`
	)}
>
	<PageStatus state={read} label="Identity reviews">
		{#snippet children({ items })}
			{#if items.length === 0}
				<p>No interface of this device waits for an identity decision.</p>
			{:else}
				<p>
					{some(items.length, 'interface identity decision')}
					{items.length === 1 ? 'waits' : 'wait'} for an admin.
					<Link href="/identity-reviews?device={deviceId}">Open the reviews</Link>
				</p>
			{/if}
		{/snippet}
	</PageStatus>
</OpenPart>
