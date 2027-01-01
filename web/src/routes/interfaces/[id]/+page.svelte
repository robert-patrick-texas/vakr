<!--
@component
The interface page (12.5, UI-002; WEB-T03, WEB-T04, WEB-T06; Appendix E.58).

What a person comes for stands in the first window of a laptop: the device and the
name with the port's state, the carrier, the circuit IDs and the comment, a strip of
figures, the range with the slider, and the graphs. The view **Three graphs** has
the traffic at full width, with the use and the errors side by side; **One graph** has a
switch between traffic and use, then the errors. The address and the browser keep
the view. Packets and the admin/oper state timeline follow. Then, in parts that open:
the numbers of all graphs in one table with the exports, identity and circuit,
current values, classification, and the identity history with prior `ifIndex` values.
One cursor moves over all graphs. A link back keeps the list's filters when the user
came from a list.
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { InterfaceDetail, Reading } from '#lib/api/types.ts';
	import { peakUse, whenText } from '#lib/charts/peak.ts';
	import {
		PERCENTILE_CHOICES,
		PERCENTILE_KEY,
		showsPercentile,
		type PercentileChoice
	} from '#lib/charts/percentile.ts';
	import { alignSeries } from '#lib/charts/series.ts';
	import StatusTimeline from '#lib/charts/StatusTimeline.svelte';
	import TimeBar from '#lib/charts/TimeBar.svelte';
	import { parted } from '#lib/format/readings.ts';
	import { shortInstant } from '#lib/format/time.ts';
	import { usePercent } from '#lib/format/units.ts';
	import AnnotationFacts from '#lib/inventory/AnnotationFacts.svelte';
	import { query as qs } from '#lib/links.ts';
	import { interfaceQuery } from '#lib/query/reads.ts';
	import { interfaceGraphQuery, timelineQuery } from '#lib/query/reads-history.ts';
	import { asChoice, keepChoice, keptChoice } from '#lib/state/choice.ts';
	import { setPageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { readRange, rangeParams, type GraphRange } from '#lib/state/range.ts';
	import { completenessNotes, noteOf, pageState } from '#lib/state/page-state.ts';
	import { keepSteps } from '#lib/state/trail.ts';
	import FigureStrip, { type Figure } from '#lib/components/FigureStrip.svelte';
	import GraphPanel from '#lib/components/GraphPanel.svelte';
	import IdentityHistory from '#lib/components/IdentityHistory.svelte';
	import InterfaceFacts from '#lib/components/InterfaceFacts.svelte';
	import InterfaceHead from '#lib/components/InterfaceHead.svelte';
	import InterfaceNumbers from '#lib/components/InterfaceNumbers.svelte';
	import OpenPart from '#lib/components/OpenPart.svelte';
	import OverCapacity from '#lib/components/OverCapacity.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';

	const VIEWS = [
		['three', 'Three graphs'],
		['one', 'One graph']
	] as const;
	type View = (typeof VIEWS)[number][0];
	const VIEW_KEY = 'vakr.interface-view';
	const GRAPHS = [
		['traffic', 'Traffic'],
		['utilization', 'Use of capacity'],
		['packets', 'Packets'],
		['errors', 'Errors']
	] as const;
	const MAIN = [
		['traffic', 'Traffic'],
		['utilization', 'Use of capacity']
	] as const;

	const id = $derived(page.params['id'] ?? '');
	const from = $derived(page.url.searchParams.get('from'));
	const back = $derived(
		from && /^\/(interfaces|devices|wan|high-priority|rankings)(\?|$)/.test(from) ? from : null
	);
	const range = $derived(readRange(page.url.searchParams));
	const params = $derived(rangeParams(range));
	const choices = VIEWS.map(([v]) => v);
	let kept = $state<View>(keptChoice(VIEW_KEY, choices, 'three'));
	const view = $derived(asChoice(page.url.searchParams.get('view'), choices) ?? kept);
	let main = $state<'traffic' | 'utilization'>('traffic');
	setPageCursor();
	const query = createQuery(() => interfaceQuery(id));
	// The same requests as the panels' (TanStack shares them): the zone, the slider, the peak.
	const traffic = createQuery(() => interfaceGraphQuery(id, 'traffic', params));
	const use = createQuery(() => interfaceGraphQuery(id, 'utilization', params));
	const zone = $derived(traffic.data?.window.timezone ?? masterZone());
	const times = $derived(
		traffic.data ? alignSeries(traffic.data.series, traffic.data.unit).xs : []
	);
	const peak = $derived(peakUse(use.data));
	let percentile = $state<PercentileChoice>(keptChoice(PERCENTILE_KEY, PERCENTILE_CHOICES, 'auto'));
	/** One choice for the traffic and the use, whichever box a person takes (E.72). */
	const level = $derived({
		percentile: traffic.data ? showsPercentile(percentile, traffic.data.window) : false,
		onPercentile: (show: boolean) => {
			percentile = show ? 'on' : 'off';
			keepChoice(PERCENTILE_KEY, percentile);
		}
	});
	const timeline = createQuery(() => timelineQuery(id, params));
	const shown = $derived(pageState(query));
	const timelineShown = $derived(
		pageState(timeline, { partial: (d) => completenessNotes(d, 'state timeline') })
	);

	/**
	 * The figures that a person reads first.
	 *
	 * @param d - The answer.
	 * @returns The figures, each from the API's own words.
	 */
	function figures(d: InterfaceDetail): Figure[] {
		const c = d.current?.current;
		const why = d.telemetry.reason ?? 'no current values';
		const none: Reading = { text: '—', value: null, reason: why, stale: false };
		const of = (used?: Reading, capacity?: Reading) =>
			used?.value == null || capacity?.value == null
				? (used?.reason ?? '')
				: `${parted(used.text)[0]} of ${parted(capacity.text)[0]}`;
		const pair = (a?: Reading, b?: Reading): Reading => {
			if (!a || !b) return none;
			// One unit for both is said once, and so is their age: "34.6 / 13.9 kpps (stale)".
			const [first, second] = [parted(a.text)[0], parted(b.text)[0]];
			const [, unit] = first.split(' ');
			const same = unit && second.endsWith(` ${unit}`);
			const text = `${same ? first.slice(0, -unit.length - 1) : first} / ${b.text}`;
			return { ...(a.value === null ? a : b), text };
		};
		return [
			{ name: 'In', reading: c?.in_rate ?? none, note: of(c?.in_util, c?.in_capacity) },
			{ name: 'Out', reading: c?.out_rate ?? none, note: of(c?.out_util, c?.out_capacity) },
			{
				name: 'Largest use',
				reading: peak
					? { text: usePercent(peak.value), value: peak.value, reason: null, stale: false }
					: { ...none, reason: noteOf(pageState(use), (v) => v.reason ?? 'no use in this window') },
				note: peak
					? `${peak.direction}bound, ${whenText(peak, (at) => shortInstant(at, zone, new Date(d.generated_at), true))}`
					: ''
			},
			{ name: 'Errors in / out', reading: c?.errors ?? none, note: 'since last sample' },
			{ name: 'Drops in / out', reading: c?.discards ?? none, note: 'since last sample' },
			{ name: 'Packets in / out', reading: pair(c?.in_pps, c?.out_pps), note: '' },
			{ name: 'Age', reading: c?.age ?? none, note: d.position && `read from ${d.position}` }
		];
	}

	/**
	 * Change the graph range or the view, keeping the return link.
	 *
	 * @param next - The new range, or null to keep it.
	 * @param nextView - The new view, or null to leave the address as it is.
	 * @param picked - The range was picked on a graph: Back goes to the one before it (E.77).
	 */
	function navigate(next: GraphRange | null, nextView: View | null, picked = false): void {
		const kept = nextView ?? page.url.searchParams.get('view');
		const to = `/interfaces/${id}${qs({ ...rangeParams(next ?? range), view: kept, from })}`;
		void keepSteps('interface', id, () => goto(to, { replace: !picked, reset: false }));
	}
</script>

<svelte:head><title>{query.data?.interface.if_name ?? 'Interface'} · vakr</title></svelte:head>

<!-- Once the interface shows, the link stands in its own lines and takes none of the graphs' room. -->
{#if back && !query.data}<p class="back"><a href={back}>← Back to the list</a></p>{/if}
<!-- Another one, by Previous or Next, starts anew: no box, no choice and no Undo of the last one. -->
{#key id}
	<PageStatus state={shown} label="Interface">
		{#snippet children(d)}
			{const c = $derived(d.current?.current ?? null)}
			<InterfaceHead detail={d} interfaceId={id} {zone} {back}>
				<ViewSwitch
					label="View"
					choices={VIEWS}
					value={view}
					onChoose={(next) => {
						kept = next;
						keepChoice(VIEW_KEY, next);
						navigate(null, next);
					}}
				/>
			</InterfaceHead>
			<FigureStrip label="Newest figures" figures={figures(d)}>
				{#snippet mark(name)}
					{#if c && name === 'In'}<OverCapacity use={[c.in_util.value]} />{/if}
					{#if c && name === 'Out'}<OverCapacity use={[c.out_util.value]} />{/if}
				{/snippet}
			</FigureStrip>

			<section aria-label="Graphs">
				<TimeBar {range} {zone} {times} onChange={(next, picked) => navigate(next, null, picked)} />
				{#if view === 'three'}
					<GraphPanel
						interfaceId={id}
						kind="traffic"
						{params}
						title="Traffic"
						height={136}
						{...level}
					/>
					<div class="pair">
						<GraphPanel
							interfaceId={id}
							kind="utilization"
							{params}
							title="Use of capacity"
							height={176}
							{...level}
						/>
						<GraphPanel interfaceId={id} kind="errors" {params} title="Errors" height={176} />
					</div>
				{:else}
					<ViewSwitch
						label="Graph"
						choices={MAIN}
						value={main}
						onChoose={(next) => (main = next)}
					/>
					{#each MAIN.filter(([kind]) => kind === main) as [kind, title] (kind)}
						<GraphPanel interfaceId={id} {kind} {params} {title} height={190} {...level} />
					{/each}
					<GraphPanel interfaceId={id} kind="errors" {params} title="Errors" height={200} />
				{/if}
				<GraphPanel interfaceId={id} kind="packets" {params} title="Packets" height={130} />

				<section aria-labelledby="timeline-h">
					<h3 id="timeline-h">State timeline</h3>
					<PageStatus state={timelineShown} label="State timeline">
						{#snippet children(t)}
							{#if t.available}
								<StatusTimeline view={t} />
								{#each t.notes as n (n)}<p class="muted note">{n}</p>{/each}
							{/if}
						{/snippet}
					</PageStatus>
				</section>
			</section>

			<div class="parts">
				<OpenPart title="Numbers of these graphs" note="one table, quality markers, CSV and JSON">
					<InterfaceNumbers interfaceId={id} {params} graphs={GRAPHS} />
				</OpenPart>
				<InterfaceFacts detail={d} />
				<AnnotationFacts interfaceId={id} />
				<OpenPart title="Identity history" note="decisions and earlier ifIndex values">
					<IdentityHistory interfaceId={id} {zone} />
					<p class="muted note">
						Identity reviews and the admin's decision are on the <a href="/identity-reviews">
							identity reviews
						</a> page. Policy explanations are not in API v1 yet.
					</p>
				</OpenPart>
			</div>
		{/snippet}
	</PageStatus>
{/key}

<style>
	.back {
		margin: 0 0 0.3rem;
	}
	.pair {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(30rem, 100%), 1fr));
		gap: 0 1rem;
	}
	.parts {
		margin-top: 1rem;
	}
	.note {
		font-size: 0.85rem;
	}
</style>
