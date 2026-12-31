<!--
@component
The lines above the graphs of a sum: which interfaces it lacks, and what a point stands for (Appendix E.80 #6;
RATE-004, UI-010, UI-014).

Example: `<SumNotes sums={graph.series} interfaces={[{ id: '…', name: 'ACME-7001' }]} />`
-->
<script lang="ts">
	import type { SummedSeries } from '#lib/charts/sums.ts';

	interface Props {
		/** The sums under these lines. Without any, no interface was measured. */
		sums: SummedSeries[];
		/** Every interface that was asked for, in the order of the reader. */
		interfaces: { id: string; name: string }[];
		/** Those that have no capacity, where the use is drawn (`SummedUse`). */
		noCapacity?: string[];
	}

	const { sums, interfaces, noCapacity = [] }: Props = $props();
	const named = (ids: readonly string[]) =>
		interfaces
			.filter(({ id }) => ids.includes(id))
			.map(({ name }) => name)
			.join(', ');
	const never = $derived(
		sums.length > 0 ? sums.flatMap((s) => s.sum.never) : interfaces.map(({ id }) => id)
	);
</script>

{#if never.length > 0}
	<p class="notice t-message t-attention" role="note">
		Not measured in this window, so not in the sum: {named(never)}.
	</p>
{/if}
{#if noCapacity.length > 0}
	<p class="muted">No capacity is known, so not in the use: {named(noCapacity)}.</p>
{/if}

<style>
	p.muted {
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
</style>
