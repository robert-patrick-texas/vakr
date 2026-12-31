<!--
@component
The section "Combined interfaces": what two to twelve interfaces carry, added up (UI-004, UI-010, RATE-004,
RATE-008; Appendix E.80).

The browser adds the graphs up (`sums.ts`), so a tick that is taken off, and another drawing of the traffic,
ask for nothing. Each collector counts the same traffic, so the section shows one at a time (MPOS-008). A wall
display has no ticks and no switch: it shows every interface, as one total.

Example: `<CombinedSection {view} number={0} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { SectionView } from '#lib/api/types.ts';
	import StatePatterns from '#lib/charts/StatePatterns.svelte';
	import { fullestOf } from '#lib/charts/sum-figures.ts';
	import { useOfSum } from '#lib/charts/sum-use.ts';
	import { sumOf } from '#lib/charts/sums.ts';
	import FigureStrip from '#lib/components/FigureStrip.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';
	import { noteNames } from '#lib/plots/plot-names.svelte.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import BandsVolume from './BandsVolume.svelte';
	import CollectorSwitch from './CollectorSwitch.svelte';
	import CombinedTraffic from './CombinedTraffic.svelte';
	import Near from './Near.svelte';
	import { frameOf } from './page-frame.ts';
	import { remembered } from './page-memory.ts';
	import PortStrip from './PortStrip.svelte';
	import { SectionChoice } from './section-choice.svelte.ts';
	import { beside } from './section-tools.svelte.ts';
	import { countedTwice, sumNames } from './sum-names.ts';
	import { SumRead } from './sum-read.svelte.ts';
	import { errorFigures, lackingIn, packetFigures, trafficFigures } from './sum-strip.ts';
	import SumGraph from './SumGraph.svelte';
	import SumNotes from './SumNotes.svelte';
	import { DROPS, GRAPH_HEIGHT, POINTS, rangeName } from './window.ts';

	interface Props {
		view: SectionView;
		/** Its place on the page, from 0. */
		number: number;
	}

	const { view, number }: Props = $props();
	const DRAWINGS = [
		['total', 'Total'],
		['stacked', 'Stacked'],
		['alone', 'Each alone']
	] as const;
	const id = $props.id();
	const page = frameOf();
	const kiosk = inKiosk();
	const choice = new SectionChoice(
		() => view,
		() => number
	);
	const off = remembered<string[]>('left out', []);
	const drawing = remembered<(typeof DRAWINGS)[number][0]>('drawing', 'total');
	const has = (look: string) => view.look === 'all' || view.look === look;
	const rated = $derived(has('traffic') || has('use'));
	const rows = $derived(view.interfaces);
	const ids = $derived(rows.map((r) => r.ref.interface_id));
	noteNames(() => rows.map((r) => r.ref.device));
	const names = $derived(sumNames(rows));
	const inSum = $derived(names.filter((n) => !off.value.includes(n.id)));
	const height = $derived(GRAPH_HEIGHT[view.height]);
	const points = $derived(POINTS[view.width]);
	const collector = $derived(choice.who[0] ?? null);
	const wanted = () => ({ ids, points, collector });
	const traffic = new SumRead(() => ({ ...wanted(), kind: 'traffic', drawn: rated }));
	const packets = new SumRead(() => ({ ...wanted(), kind: 'packets', drawn: has('packets') }));
	const errors = new SumRead(() => ({ ...wanted(), kind: 'errors', drawn: has('errors') }));

	/**
	 * The graphs of the interfaces whose tick is on.
	 *
	 * @param read - One kind of graph.
	 * @returns The interfaces, each with its graph.
	 */
	const partsOf = (read: SumRead) =>
		inSum.map((n) => ({ ...n, view: read.views.find((v) => v.subject_id === n.id) }));
	const circuits = $derived(partsOf(traffic));
	const rate = $derived(sumOf(circuits));
	const use = $derived(useOfSum(circuits));
	const packet = $derived(sumOf(partsOf(packets)));
	const error = $derived(sumOf(partsOf(errors)));
	const nameOf = (one: string) => names.find((n) => n.id === one)?.name ?? '';
	const figures = $derived.by(() => {
		const { zone } = page();
		const all = { sum: rate, use, fullest: fullestOf(circuits, zone), state: traffic.state };
		return [
			...(rated ? trafficFigures(all, nameOf, zone) : []),
			...(has('errors') ? errorFigures({ sum: error, state: errors.state }, zone) : []),
			...(has('packets') ? packetFigures({ sum: packet, state: packets.state }, zone) : [])
		];
	});
	const twice = $derived(
		countedTwice(rows.filter((r) => inSum.some((n) => n.id === r.ref.interface_id)))
	);
	const sums = $derived([rate, packet, error].filter((sum) => sum?.available));
	const lacking = $derived(lackingIn(sums.flatMap((sum) => sum?.series ?? [])));

	/** How high each graph was when it was last drawn, so that nothing jumps while another range loads. */
	const heights = $state<Record<string, number>>({});
	/** The same for the lines above the graphs: what they say of the old range goes, and their room stays. */
	let linesHeight = $state(0);
	const waiting = $derived([traffic, packets, errors].some((r) => r.state.kind === 'loading'));

	/**
	 * Take an interface out of the sum, or put it back.
	 *
	 * @param one - Its UUID.
	 * @param on - Whether its tick is on now.
	 */
	function tick(one: string, on: boolean): void {
		off.value = on ? off.value.filter((other) => other !== one) : [...off.value, one];
	}
	beside(() => tools);
</script>

{#snippet tools()}
	<div class="tools">
		{#if has('traffic') && !kiosk}
			<ViewSwitch
				label="Traffic"
				choices={DRAWINGS}
				value={drawing.value}
				onChoose={(next) => (drawing.value = next)}
			/>
		{/if}
		<CollectorSwitch value={choice.who} onChoose={choice.choose} />
	</div>
{/snippet}

{#snippet trafficGraph()}
	{#if rate}
		<CombinedTraffic
			drawing={drawing.value}
			sum={rate}
			{circuits}
			read={traffic}
			subject={view.title}
			{points}
			{collector}
			{height}
		/>
	{/if}
{/snippet}
{#snippet useGraph()}
	{#if use}
		<!-- Beside the errors with their drops it is as high as both. -->
		{const high = $derived(height + (view.look === 'all' ? DROPS : 0))}
		<SumGraph kind="use" title="Use of capacity" view={use} subject={view.title} height={high} />
	{/if}
{/snippet}
{#snippet errorsGraph()}
	{#if error}
		<SumGraph kind="errors" title="Errors" view={error} subject={view.title} {height} />
	{/if}
{/snippet}
{#snippet packetsGraph()}
	{#if packet}
		<SumGraph kind="packets" title="Packets" view={packet} subject={view.title} {height} />
	{/if}
{/snippet}

<!-- A graph has its room before its answers are there: what stands under it is not in sight by mistake. -->
{#snippet cell(label: string, read: SumRead, room: number, wide: boolean, graph: Snippet)}
	{const loading = $derived(read.state.kind === 'loading')}
	<div
		class={{ wide }}
		style:min-height={loading ? `${heights[label] ?? room + 26}px` : null}
		bind:offsetHeight={
			null,
			(now) => {
				if (read.state.kind === 'ready') heights[label] = now ?? 0;
			}
		}
	>
		<PageStatus state={read.state} {label}>{@render graph()}</PageStatus>
	</div>
{/snippet}

{#if rows.length === 0}
	<p class="muted">No interface to add up.</p>
{:else}
	<div data-testid="combined-{number}">
		<FigureStrip label="Newest figures of the sum" {figures} testid="sum-figures" />
		{#each twice as line (line)}
			<p class="notice t-message t-attention" role="note" data-testid="counted-twice">{line}</p>
		{/each}
		{#if inSum.length === 0}
			<p class="muted">Tick an interface to add it up.</p>
		{:else}
			<div
				class="lines"
				style:min-height={waiting ? `${linesHeight}px` : null}
				bind:offsetHeight={
					null,
					(now) => {
						if (!waiting) linesHeight = now ?? 0;
					}
				}
			>
				{#if sums.length > 0}
					<SumNotes
						sums={lacking.told}
						interfaces={inSum}
						noCapacity={has('use') ? use?.noCapacity : []}
					/>
				{/if}
				{#each lacking.apart as { words, ids: some } (words)}
					<p class="line muted">{words}: {some.map(nameOf).join(', ')}.</p>
				{/each}
			</div>
			<div class="graphs">
				{#if has('traffic')}{@render cell('Traffic', traffic, height, true, trafficGraph)}{/if}
				{#if has('use')}{@render cell('Use of capacity', traffic, height, false, useGraph)}{/if}
				{#if has('errors')}{@render cell('Errors', errors, height + DROPS, false, errorsGraph)}{/if}
				{#if has('packets')}{@render cell('Packets', packets, height, true, packetsGraph)}{/if}
			</div>
		{/if}
		<BandsVolume
			circuits={names}
			noun="Interface"
			{collector}
			off={off.value}
			onTick={kiosk ? undefined : tick}
		/>
		<StatePatterns {id} />
		<div class="ports">
			{#each names as port (port.id)}
				<Near height={40}>
					<!-- Made anew for another range: "up" of the old one says nothing of this one. -->
					{#key rangeName(page())}<PortStrip {port} {collector} patterns={id} />{/key}
				</Near>
			{/each}
		</div>
	</div>
{/if}

<style>
	.tools {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 1rem;
		align-items: center;
	}
	/* The margins of the lines count in its height. */
	.lines {
		display: flow-root;
	}
	.line {
		margin: 0 0 0.2rem;
		font-size: 0.87rem;
	}
	.graphs {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(30rem, 100%), 1fr));
		gap: 0.2rem 1rem;
	}
	.graphs > div {
		min-width: 0;
	}
	.wide {
		grid-column: 1 / -1;
	}
	.ports {
		margin-top: 0.7rem;
	}
</style>
