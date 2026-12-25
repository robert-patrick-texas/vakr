<!--
@component
A plot of latency for the devices of a section: it reads them, draws the look, and says in words
what is drawn and what is not (Appendix E.63 #14 to #20; MPOS-008, UI-011, UI-014).

The two scatter plots read and draw only what stands out, until a reader asks for the others too.
Every other plot reads all devices of this part of the section. A map can turn to one site alone.

Example: `<LatencyPlot {selection} look="map" perSite="one" who={choice.who} … />`
-->
<script lang="ts">
	import { describeFailure } from '#lib/api/errors.ts';
	import type { SelectionView } from '#lib/api/types.ts';
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';
	import { frameOf } from '#lib/dashboards/page-frame.ts';
	import { remembered } from '#lib/dashboards/page-memory.ts';
	import { DEVICES_PER_REQUEST } from '#lib/query/reads-page.ts';
	import { keepChoice, keptChoice } from '#lib/state/choice.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import Drawing from './Drawing.svelte';
	import { LatencyReads } from './latency-reads.svelte.ts';
	import { drawnRows, markState, views } from './marks.ts';
	import PlotKey from './PlotKey.svelte';
	import PlotTable from './PlotTable.svelte';
	import SiteAlone from './SiteAlone.svelte';
	import { countsFor, countWords, noneWords, restWords } from './words.ts';

	interface Props {
		selection: SelectionView;
		look: string;
		perSite: 'one' | 'two' | 'all';
		/** The collectors to draw. */
		who: string[];
		/** The reader looks at other collectors than the ones the answer was sorted by. */
		changed: boolean;
		/** The height of the section, in CSS pixels. */
		size: number;
		full: boolean;
	}

	const { selection, look, perSite, who, changed, size, full }: Props = $props();
	const SHADOWS = [['shadow', 'Shadow'], ['trail', 'Trail'], ['off', 'Off']] as const; // prettier-ignore
	const SHADOW_KEY = 'vakr.shadow';
	const MOVES = { large: 'large moves alone', '10ms': 'moves of 10 ms and more', '5ms': 'moves of 5 ms and more' }; // prettier-ignore
	const page = frameOf();
	const kiosk = inKiosk();
	let shadow = $state(keptChoice(SHADOW_KEY, ['shadow', 'trail', 'off'] as const, 'shadow'));
	const normal = remembered('normal', false);
	/** The site that a map shows alone; empty for all. */
	const alone = remembered('alone', '');
	const scatter = $derived(look === 'usual' || look === 'delay_loss');
	const round = $derived(look === 'radar' || look === 'map');
	/** The first ones stand out, so a scatter plot reads no more than those (E.61 #13). */
	const enough = $derived(
		scatter && !normal.value && !changed && perSite === 'all' && selection.latency
			? Math.min(selection.latency.stands_out, DEVICES_PER_REQUEST)
			: selection.devices.length
	);
	const read = new LatencyReads(
		() => selection.devices.slice(0, enough).map((d) => d.device_id),
		() => (look === 'map' ? alone.value : ''),
		() => page().moment
	);
	const rows = $derived(read.rows);
	/** Nothing is said of the devices while telemetry cannot be read (invariant 2). */
	const unread = $derived(page().unread ?? read.unread);
	const drawn = $derived(scatter ? drawnRows(rows, who, look === 'usual', normal.value) : rows);
	const states = $derived([
		...new Set(drawn.flatMap((r) => views(r, who).map((p) => markState(p))))
	]);
	const counts = $derived(countsFor(selection, who));
	const said = $derived({ look, counts, rows, who, drawn: drawn.length, sites: perSite !== 'all', normal: normal.value }); // prettier-ignore
</script>

{#if !kiosk && (round || scatter)}
	<div class="choices">
		{#if look === 'map'}
			<SiteAlone
				devices={selection.devices}
				value={alone.value}
				onChoose={(next) => (alone.value = next)}
			/>
		{/if}
		{#if round}
			<ViewSwitch
				label="Far from usual"
				choices={SHADOWS}
				value={shadow}
				onChoose={(next) => {
					shadow = next;
					keepChoice(SHADOW_KEY, next);
				}}
			/>
		{/if}
	</div>
{/if}
{#if read.failed}
	<p class="notice t-message t-attention" role="status">
		Latency not read: {describeFailure(read.failed).detail}
	</p>
{:else if unread}
	<p class="notice t-message t-attention" role="status" data-testid="unread">
		Telemetry cannot be read, so nothing is known of the latency of these devices: {unread}.
	</p>
{/if}
{#if read.waiting && rows.length === 0}
	<p class="muted" data-state="loading" aria-busy="true">Loading the latency…</p>
{:else if drawn.length > 0}
	<div data-plot={look} data-drawn={drawn.length}>
		<Drawing
			{look}
			rows={drawn}
			{who}
			{size}
			{full}
			{shadow}
			moves={read.moves}
			{perSite}
			alone={alone.value !== ''}
		/>
	</div>
	<PlotKey
		collectors={page().collectors}
		{who}
		{states}
		bars={look === 'bars' || look === 'columns'}
	/>
{:else if scatter && !read.failed && !unread}
	<p data-plot={look} data-drawn="0">{noneWords(said)}</p>
{/if}
<p class="words muted" data-testid="plot-words">
	{#if counts && !unread && alone.value === ''}
		{scatter ? restWords(said) : ''}
		{perSite === 'all' ? '' : `Of all ${counts.devices}:`}
		{countWords(counts)}
	{/if}
	{#if rows.length > 0}Far counts {MOVES[read.moves]}.{/if}
	{#if scatter && !kiosk && !unread}
		<button
			type="button"
			aria-pressed={normal.value}
			onclick={() => (normal.value = !normal.value)}
		>
			{normal.value ? 'Hide the normal ones' : 'Draw them too'}
		</button>
	{/if}
</p>
{#if rows.length > 0}<PlotTable rows={scatter ? drawn : rows} {who} />{/if}

<style>
	.choices {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 1.2rem;
		align-items: center;
		margin-bottom: 0.3rem;
	}
	.words {
		margin: 0.3rem 0 0;
		font-size: 0.87rem;
	}
	.words button {
		margin-left: 0.4rem;
		padding: 0.1rem 0.6rem;
	}
</style>
