<!--
@component
The device page (12.4, UI-003, UI-016, UI-017; WEB-T02, WEB-T03, WEB-T11; Appendix E.58).

What a person comes for stands in the first window of a laptop: the name with
its state in words and the actions, one line of facts, a strip of figures, the
range with the slider, a ping strip for each collector, and the delay graph.
Then the interfaces, as a table or as graph cards. Below them, in parts that
open: the numbers and notes of the graphs, every fact the API gives, the
hardware beside what hirdir declares (ADR-038), its changes, the newest manual
rediscovery (DISC-003, E.48; operators and admins), and the open identity
reviews. Facts from stale evidence say so. A device that is down says since
when, and when it last answered.
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { canSetState, masterZone } from '#lib/api/session.svelte.ts';
	import { delayTimes, hasReading } from '#lib/charts/latency.ts';
	import TimeBar from '#lib/charts/TimeBar.svelte';
	import { lastAnswer } from '#lib/format/since.ts';
	import { Rediscovery } from '#lib/operations/rediscovery.svelte.ts';
	import { deviceQuery } from '#lib/query/reads.ts';
	import { reachabilityQuery } from '#lib/query/reads-history.ts';
	import { keepChoice, keptChoice } from '#lib/state/choice.ts';
	import { setPageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { readRange, rangeParams, type GraphRange } from '#lib/state/range.ts';
	import { healthNotes, pageState } from '#lib/state/page-state.ts';
	import { keepSteps } from '#lib/state/trail.ts';
	import { query as qs } from '#lib/links.ts';
	import DevicePages from '#lib/dashboards/DevicePages.svelte';
	import DeviceCollectors from '#lib/inventory/DeviceCollectors.svelte';
	import DelayNumbers from '#lib/components/DelayNumbers.svelte';
	import DeviceFacts from '#lib/components/DeviceFacts.svelte';
	import DeviceFigures from '#lib/components/DeviceFigures.svelte';
	import DeviceHardware from '#lib/components/DeviceHardware.svelte';
	import DeviceHead from '#lib/components/DeviceHead.svelte';
	import DeviceInterfaces from '#lib/components/DeviceInterfaces.svelte';
	import IdentityReviewsPart from '#lib/components/IdentityReviewsPart.svelte';
	import OpenPart from '#lib/components/OpenPart.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import ReachabilitySection from '#lib/components/ReachabilitySection.svelte';
	import RediscoverPanel from '#lib/components/RediscoverPanel.svelte';
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';

	/** How the delay can be drawn (E.58 #6). A browser keeps `range`, the first name of the smoke (E.71). */
	const DRAWINGS = [
		['range', 'Smoke'],
		['line', 'Line'],
		['colour', 'Colour']
	] as const;
	type Drawing = (typeof DRAWINGS)[number][0];
	const DRAWING_KEY = 'vakr.delay';
	const VIEWS = [
		['table', 'Table'],
		['graphs', 'Graphs']
	] as const;

	const id = $derived(page.params['id'] ?? '');
	const range = $derived(readRange(page.url.searchParams));
	const params = $derived(rangeParams(range));
	const view = $derived(page.url.searchParams.get('view') === 'graphs' ? 'graphs' : 'table');
	let drawing = $state<Drawing>(
		keptChoice(
			DRAWING_KEY,
			DRAWINGS.map(([d]) => d),
			'range'
		)
	);
	setPageCursor();
	const rediscovery = new Rediscovery(() => id, canSetState);
	const query = createQuery(() => deviceQuery(id));
	// The same request as the reachability section's (TanStack shares it): it names the zone.
	const reach = createQuery(() => reachabilityQuery(id, params));
	const zone = $derived(reach.data?.window.timezone ?? masterZone());
	const times = $derived(delayTimes((reach.data?.positions ?? []).filter(hasReading)));
	/** Only a window that ends now tells when the device last answered. */
	const last = $derived(reach.data?.window.preset ? lastAnswer(reach.data) : undefined);
	const shown = $derived(
		pageState(query, {
			partial: (d) => [
				...healthNotes(d.health),
				...(d.interfaces_truncated ? ['Only part of the interfaces is listed.'] : [])
			],
			stale: (d) =>
				d.row.freshness.value === 'stale'
					? 'its newest evidence is too old; the values are not current.'
					: null
		})
	);

	/**
	 * Change the range or the interface view, keeping the rest of the URL.
	 *
	 * @param next - The new range, or `null` to keep it.
	 * @param nextView - The interface view.
	 * @param picked - The range was picked on a graph: Back goes to the one before it (E.77).
	 */
	function navigate(next: GraphRange | null, nextView: string, picked = false): void {
		const r = rangeParams(next ?? range);
		const q = qs({ ...r, view: nextView === 'graphs' ? 'graphs' : null });
		void keepSteps('device', id, () =>
			goto(`/devices/${id}${q}`, { replace: !picked, reset: false })
		);
	}
</script>

<svelte:head><title>{query.data?.row.name ?? 'Device'} · vakr</title></svelte:head>

<!-- Another one, by Previous or Next, starts anew: no box, no choice and no Undo of the last one. -->
{#key id}
	<PageStatus state={shown} label="Device">
		{#snippet children(d)}
			<DeviceHead detail={d} deviceId={id} {rediscovery} {last} {zone} />
			{#each d.warnings as w (w)}<p class="notice t-message t-attention" role="note">{w}</p>{/each}
			<DeviceFigures detail={d} />

			<section aria-label="Reachability">
				<TimeBar
					{range}
					{zone}
					{times}
					lossAxis
					onChange={(r, picked) => navigate(r, view, picked)}
				>
					<ViewSwitch
						label="Show delay as"
						choices={DRAWINGS}
						value={drawing}
						onChoose={(next) => {
							drawing = next;
							keepChoice(DRAWING_KEY, next);
						}}
					/>
				</TimeBar>
				<ReachabilitySection
					deviceId={id}
					{params}
					{drawing}
					down={d.row.status.color === 'red' ? d.row.status_since : null}
				/>
			</section>

			<section class="interfaces" aria-labelledby="ifaces-h">
				<div class="row">
					<h2 id="ifaces-h">Interfaces ({d.interfaces_total})</h2>
					<ViewSwitch
						label="Interface view"
						choices={VIEWS}
						value={view}
						onChoose={(next) => navigate(null, next)}
					/>
				</div>
				<DeviceInterfaces deviceId={id} {view} range={params} />
			</section>

			<div class="parts">
				<DevicePages deviceId={id} />
				<OpenPart title="About these graphs" note="numbers, notes, quality markers, CSV and JSON">
					<DelayNumbers deviceId={id} {params} />
				</OpenPart>
				<OpenPart title="All facts" note="{d.facts.length} facts, and each collector's verdict">
					<DeviceFacts detail={d} />
				</OpenPart>
				<DeviceCollectors deviceId={id} positions={d.row.positions} />
				<DeviceHardware deviceId={id} {zone} />
				{#if canSetState()}<RediscoverPanel {rediscovery} />{/if}
				<IdentityReviewsPart deviceId={id} />
			</div>
		{/snippet}
	</PageStatus>
{/key}

<style>
	.interfaces {
		margin-top: 0.8rem;
	}
	.interfaces h2 {
		margin: 0;
	}
	.parts {
		margin-top: 1rem;
	}
</style>
