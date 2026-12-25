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
	import type { DeviceAnswer, Reading } from '#lib/api/types.ts';
	import { delayTimes, hasReading } from '#lib/charts/latency.ts';
	import TimeBar from '#lib/charts/TimeBar.svelte';
	import { lastAnswer } from '#lib/format/since.ts';
	import { Rediscovery } from '#lib/operations/rediscovery.svelte.ts';
	import { deviceQuery } from '#lib/query/reads.ts';
	import { reviewsQuery } from '#lib/query/reads-catalog.ts';
	import { reachabilityQuery } from '#lib/query/reads-history.ts';
	import { keepChoice, keptChoice } from '#lib/state/choice.ts';
	import { setPageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { readRange, rangeParams, type GraphRange } from '#lib/state/range.ts';
	import { healthNotes, noteOf, pageState } from '#lib/state/page-state.ts';
	import { query as qs } from '#lib/links.ts';
	import DelayNumbers from '#lib/components/DelayNumbers.svelte';
	import DeviceFacts from '#lib/components/DeviceFacts.svelte';
	import DeviceHardware from '#lib/components/DeviceHardware.svelte';
	import DeviceHead from '#lib/components/DeviceHead.svelte';
	import DeviceInterfaces from '#lib/components/DeviceInterfaces.svelte';
	import FigureStrip, { type Figure } from '#lib/components/FigureStrip.svelte';
	import OpenPart from '#lib/components/OpenPart.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import ReachabilitySection from '#lib/components/ReachabilitySection.svelte';
	import RediscoverPanel from '#lib/components/RediscoverPanel.svelte';
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';

	/** How the delay can be drawn (E.58 #6). */
	const DRAWINGS = [
		['line', 'Line'],
		['range', 'Line and range'],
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
	const reviews = createQuery(() => reviewsQuery(id, null));
	const reviewsRead = $derived(pageState(reviews));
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
	 * The figures that a person reads first.
	 *
	 * @param d - The answer.
	 * @returns Six figures, each from the API's own words.
	 */
	function figures(d: DeviceAnswer): Figure[] {
		const { row } = d;
		const fact = (label: string): Reading =>
			(d.facts.find(([name]) => String(name) === label)?.[1] as Reading | undefined) ?? {
				text: '—',
				value: null,
				reason: 'not in the answer',
				stale: false
			};
		const from = row.collector.value === null ? '' : `from ${row.collector.text}`;
		// The count comes from the inventory. Without a fresh SNMP answer it is the last one known.
		const counted = row.freshness.value === 'fresh' && row.snmp.value === 'responding';
		return [
			{ name: 'Loss', reading: row.loss, note: from },
			{ name: 'Delay, median', reading: row.latency, note: from },
			{ name: 'Jitter', reading: fact('Jitter'), note: from },
			{ name: 'SNMP', reading: row.snmp, note: `polled ${row.last_poll.text}` },
			{ name: 'Agent up', reading: row.uptime, note: 'SNMP agent, not chassis' },
			{
				name: 'Interfaces up',
				reading: { ...row.interfaces, stale: !counted },
				note: counted ? 'active / total' : 'last known'
			}
		];
	}

	/**
	 * Change the range or the interface view, keeping the rest of the URL.
	 *
	 * @param next - The new range, or `null` to keep it.
	 * @param nextView - The interface view.
	 */
	function navigate(next: GraphRange | null, nextView: string): void {
		const r = rangeParams(next ?? range);
		const q = qs({ ...r, view: nextView === 'graphs' ? 'graphs' : null });
		void goto(`/devices/${id}${q}`, { replace: true, reset: false });
	}
</script>

<svelte:head><title>{query.data?.row.name ?? 'Device'} · vakr</title></svelte:head>

<!-- Another one, by Previous or Next, starts anew: no box, no choice and no Undo of the last one. -->
{#key id}
	<PageStatus state={shown} label="Device">
		{#snippet children(d)}
			<DeviceHead detail={d} deviceId={id} {rediscovery} {last} {zone} />
			{#each d.warnings as w (w)}<p class="notice t-message t-attention" role="note">{w}</p>{/each}
			<FigureStrip label="Newest figures" figures={figures(d)} />

			<section aria-label="Reachability">
				<TimeBar {range} {zone} {times} lossAxis onChange={(r) => navigate(r, view)}>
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
				<ReachabilitySection deviceId={id} {params} {drawing} />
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
				<OpenPart title="About these graphs" note="numbers, notes, quality markers, CSV and JSON">
					<DelayNumbers deviceId={id} {params} />
				</OpenPart>
				<OpenPart title="All facts" note="{d.facts.length} facts, and each collector's verdict">
					<DeviceFacts detail={d} />
				</OpenPart>
				<DeviceHardware deviceId={id} {zone} />
				{#if canSetState()}<RediscoverPanel {rediscovery} />{/if}
				<OpenPart
					title="Identity reviews"
					note={noteOf(reviewsRead, ({ items }) =>
						items.length === 0 ? 'none open' : `${items.length} waiting for an admin`
					)}
				>
					<PageStatus state={reviewsRead} label="Identity reviews">
						{#snippet children({ items })}
							{#if items.length === 0}
								<p>No interface of this device waits for an identity decision.</p>
							{:else}
								<p>
									{items.length} interface identity decision(s) wait for an admin.
									<a href="/identity-reviews?device={id}">Open the reviews</a>
								</p>
							{/if}
						{/snippet}
					</PageStatus>
				</OpenPart>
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
