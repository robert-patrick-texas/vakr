<!--
@component
A plot of latency for the devices of a section: it reads them, draws the look, and says in words
what is drawn and what is not (Appendix E.63 #14 to #20; MPOS-008, UI-011, UI-014).

The two scatter plots read and draw only what stands out, until a reader asks for the others too.
Every other plot reads all devices of this part of the section. A map can turn to one site alone.

Example: `<LatencyPlot {selection} look="map" perSite="one" who={choice.who} … />`
-->
<script lang="ts">
	import { createQueries, createQuery } from '@tanstack/svelte-query';
	import { describeFailure } from '#lib/api/errors.ts';
	import type { SelectionView } from '#lib/api/types.ts';
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';
	import { frameOf } from '#lib/dashboards/page-frame.ts';
	import {
		DEVICES_PER_REQUEST,
		latencyQuery,
		siteLatencyQuery
	} from '#lib/query/reads-sections.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import { keepChoice, keptChoice } from '#lib/state/choice.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import Drawing from './Drawing.svelte';
	import { countWords, drawnRows, markState, SCATTER_MOST, views } from './marks.ts';
	import PlotKey from './PlotKey.svelte';
	import PlotTable from './PlotTable.svelte';
	import SiteAlone from './SiteAlone.svelte';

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
	let normal = $state(false);
	/** The site that a map shows alone; empty for all. */
	let alone = $state('');
	const scatter = $derived(look === 'usual' || look === 'delay_loss');
	const round = $derived(look === 'radar' || look === 'map');
	/** The first ones stand out, so a scatter plot reads no more than those (E.61 #13). */
	const enough = $derived(
		scatter && !normal && !changed && perSite === 'all' && selection.latency
			? Math.min(selection.latency.stands_out, DEVICES_PER_REQUEST)
			: selection.devices.length
	);
	const ids = $derived(selection.devices.slice(0, enough).map((d) => d.device_id));
	const read = createQueries(() => ({
		queries: groupsOf(ids, DEVICES_PER_REQUEST).map((g) => latencyQuery(g, page().moment))
	}));
	const site = createQuery(() => ({
		...siteLatencyQuery(alone, page().moment),
		enabled: alone !== ''
	}));
	const answers = $derived(
		(alone === '' ? read.map((q) => q.data) : [site.data]).flatMap((a) => (a ? [a] : []))
	);
	const rows = $derived(answers.flatMap((a) => a.rows));
	const waiting = $derived(alone === '' ? read.some((q) => q.isPending) : site.isPending);
	const failed = $derived((alone === '' ? read.find((q) => q.error)?.error : site.error) ?? null);
	const unread = $derived(answers.find((a) => !a.available)?.reason ?? null);
	const moves = $derived(answers[0]?.moves ?? 'large');
	const drawn = $derived(scatter ? drawnRows(rows, who, look === 'usual', normal) : rows);
	const states = $derived([
		...new Set(drawn.flatMap((r) => views(r, who).map((p) => markState(p))))
	]);
	/** What a scatter plot leaves out, in words that claim no more than is known. */
	const rest = $derived.by(() => {
		const c = selection.latency;
		if (!scatter || !c) return '';
		const well = Math.max(0, c.devices - c.stands_out - c.no_reading);
		const over = Math.min(c.stands_out, rows.length) - drawn.length;
		return [
			!normal && well > 0
				? `${well} ${well === 1 ? 'device is' : 'devices are'} within their usual and not drawn.`
				: '',
			look === 'usual' && !normal && over > 0 && drawn.length < SCATTER_MOST
				? `${over} more stand out in another way: see Delay and loss.`
				: '',
			drawn.length >= SCATTER_MOST ? `The first ${SCATTER_MOST} are drawn, the worst first.` : ''
		]
			.filter(Boolean)
			.join(' ');
	});
</script>

{#if !kiosk && (round || scatter)}
	<div class="choices">
		{#if look === 'map'}
			<SiteAlone devices={selection.devices} value={alone} onChoose={(next) => (alone = next)} />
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
{#if failed}
	<p class="notice t-message t-attention" role="status">
		Latency not read: {describeFailure(failed).detail}
	</p>
{:else if unread}
	<p class="notice t-message t-attention" role="status">Latency not available: {unread}.</p>
{/if}
{#if waiting && rows.length === 0 && ids.length > 0}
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
			{moves}
			{perSite}
			alone={alone !== ''}
		/>
	</div>
	<PlotKey
		collectors={page().collectors}
		{who}
		{states}
		bars={look === 'bars' || look === 'columns'}
	/>
{:else if scatter && !failed && !unread}
	<p data-plot={look} data-drawn="0">
		{look === 'usual' ? 'No device is far from its usual delay.' : 'No device stands out.'}
	</p>
{/if}
<p class="words muted" data-testid="plot-words">
	{rest}
	{#if selection.latency && alone === ''}{countWords(selection.latency)}{/if}
	{#if rows.length > 0}Far counts {MOVES[moves]}.{/if}
	{#if scatter && !kiosk}
		<button type="button" aria-pressed={normal} onclick={() => (normal = !normal)}>
			{normal ? 'Hide the normal ones' : 'Draw them too'}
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
