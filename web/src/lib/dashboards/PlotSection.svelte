<!--
@component
The section "Devices on a plot" (Appendix E.61 #4, #11; E.63 #14 to #20; UI-004, MPOS-008).

The nine looks: radar, against usual, delay and loss, latency map, ranked bars and columns, dots on
lines, squares, and a table with strips. The line on top names the devices and the collector.

Example: `<PlotSection {view} number={3} />`
-->
<script lang="ts">
	import type { SectionView } from '#lib/api/types.ts';
	import SiteBoard from '#lib/components/SiteBoard.svelte';
	import LatencyPlot from '#lib/plots/LatencyPlot.svelte';
	import Strips from '#lib/plots/Strips.svelte';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import CollectorSwitch from './CollectorSwitch.svelte';
	import { remembered } from './page-memory.ts';
	import SectionPager from './SectionPager.svelte';
	import { SectionChoice } from './section-choice.svelte.ts';
	import { beside } from './section-tools.svelte.ts';
	import { PLOT_HEIGHT } from './window.ts';

	interface Props {
		view: SectionView;
		number: number;
	}

	const { view, number }: Props = $props();
	/** Lines of a table with strips that are read at one time: two requests (E.60 #10). */
	const LINES = 24;
	const kiosk = inKiosk();
	const choice = new SectionChoice(
		() => view,
		() => number
	);
	const selection = $derived(choice.view.selection ?? null);
	const from = remembered('lines', 0);
	const start = $derived(from.value);
	const devices = $derived(selection?.devices ?? []);
	const many = $derived(
		selection ? `${selection.total} ${selection.total === 1 ? 'device' : 'devices'}` : ''
	);
	const PER_SITE = { one: ', one for each site', two: ', the best and the worst two of each site', all: '' }; // prettier-ignore
	beside(() => who);
</script>

{#snippet who()}
	{#if view.look !== 'squares'}
		<CollectorSwitch value={choice.who} together onChoose={choice.choose} />
	{/if}
{/snippet}

{#if selection}
	<div class="line">
		<span class="muted" data-testid="plot-devices">
			{many}: {selection.text}{PER_SITE[view.per_site ?? 'all']}
		</span>
	</div>
	{#if devices.length === 0}
		<p class="muted">No device to draw.</p>
	{:else if view.look === 'squares'}
		<SiteBoard view={{ sites: selection.board, devices: selection.drawn }} only={devices} />
	{:else if view.look === 'strips'}
		<Strips
			devices={devices.slice(start, start + LINES)}
			who={choice.who}
			brief={view.width === 'half'}
		/>
		{#if devices.length > LINES}
			<div class="line">
				<span class="muted">
					{start + 1} to {Math.min(start + LINES, devices.length)} of {devices.length}
				</span>
				{#if !kiosk}
					<button type="button" disabled={start === 0} onclick={() => (from.value = start - LINES)}>
						Previous
					</button>
					<button
						type="button"
						disabled={start + LINES >= devices.length}
						onclick={() => (from.value = start + LINES)}
					>
						Next
					</button>
				{/if}
			</div>
		{/if}
	{:else}
		<LatencyPlot
			{selection}
			look={view.look}
			perSite={view.per_site ?? 'all'}
			who={choice.who}
			changed={choice.changed}
			size={PLOT_HEIGHT[view.height]}
			full={view.width === 'full'}
		/>
	{/if}
	{#if view.look !== 'squares'}
		<SectionPager
			{choice}
			shown={devices.length}
			total={selection.drawn}
			first={view.selection?.devices.length ?? 0}
			noun="devices"
		/>
	{/if}
{/if}

<style>
	.line {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 0.8rem;
		align-items: center;
		margin-bottom: 0.3rem;
		font-size: 0.87rem;
	}
</style>
