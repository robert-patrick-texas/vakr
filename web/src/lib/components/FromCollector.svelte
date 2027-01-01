<!--
@component
Names the collector of a row, where it is not the one of the page (MPOS-008; Appendix E.87 #2).

Some devices are read by one collector alone. Their rows then have its values, on both nodes, and say so.
Every other row shows nothing here.

Example: `<FromCollector position={row.position} />`
-->
<script lang="ts">
	import { collectorName } from '#lib/format/collector-name.ts';

	interface Props {
		/** The collector that the API names for the row; null for that of the page. */
		position: string | null | undefined;
	}

	const { position }: Props = $props();
	const name = $derived(position ? collectorName({ position }) : '');
</script>

{#if name}
	<span class="tag t-badge" data-testid="from-collector" title="Values from the collector {name}">
		<span class="sr-only">values from</span>
		{name}
	</span>
{/if}

<style>
	.tag {
		display: inline-block;
		padding: 0 0.3rem;
		font-size: 0.8em;
		white-space: nowrap;
	}
</style>
