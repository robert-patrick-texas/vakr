<!--
@component
What a device's ping strips and delay graph rest on, once: how to read them, the counts, the
notes of the API, the table of numbers, the quality markers and the exports (12.6, 12.8, UI-010,
API-012; Appendix E.58 #3).

It reads the same answer as `ReachabilitySection` (TanStack shares it).

Example: `<DelayNumbers deviceId={id} params={{ range: '24h' }} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { LatencyView, PositionLatency } from '#lib/api/types.ts';
	import GraphDetails from '#lib/charts/GraphDetails.svelte';
	import { formatInstant } from '#lib/format/time.ts';
	import { reachabilityExportHref } from '#lib/links.ts';
	import { reachabilityQuery, type GraphParams } from '#lib/query/reads-history.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from './PageStatus.svelte';

	interface Props {
		deviceId: string;
		params: GraphParams;
		/** The collectors to tell of; every one when left out (E.61 #12). */
		who?: readonly string[] | undefined;
		/** The window is closed, and somebody else reads it: nothing is read anew here (E.63 #3). */
		closed?: boolean;
	}

	const { deviceId, params, who, closed = false }: Props = $props();
	const query = createQuery(() => ({
		...reachabilityQuery(deviceId, params),
		...(closed ? { staleTime: Infinity, refetchInterval: false as const } : {}),
		select: (d: LatencyView) =>
			who ? { ...d, positions: d.positions.filter((p) => who.includes(p.collector_id)) } : d
	}));
	/** A wall display has nobody to take a file (UI-013). */
	const kiosk = inKiosk();
	const files = $derived([
		{ label: 'CSV', href: reachabilityExportHref(deviceId, 'csv', params) },
		{ label: 'JSON', href: reachabilityExportHref(deviceId, 'json', params) }
	]);
	const exports = $derived(kiosk ? [] : files);

	/**
	 * Say how many polls lost a probe, and how many probes were answered.
	 *
	 * The counts are the API's, because a step of the graph can hold many polls (E.56 #14).
	 *
	 * @param p - The collector's entry.
	 * @param zone - The display zone.
	 * @returns Sentences.
	 */
	function counted(p: PositionLatency, zone: string): string {
		const { measured, with_loss, unanswered, counted_from, reason } = p.polls;
		const rtts = p.probes.flatMap((probe) => probe.rtts_us);
		const answered = rtts.filter((rtt) => rtt !== null).length;
		return [
			measured === null
				? `Polls with loss: not known${reason ? ` (${reason})` : ''}.`
				: measured === 0
					? 'Not measured in this window.'
					: `Polls with loss: ${with_loss} of ${measured}; with every probe lost: ${unanswered}.`,
			counted_from ? `Counted from ${formatInstant(counted_from, zone)}.` : null,
			measured !== null && reason ? `${reason}.` : null,
			rtts.length > 0 ? `${answered} of ${rtts.length} probes answered.` : null,
			p.probes_truncated ? 'Only part of the probes are shown (point cap).' : null
		]
			.filter(Boolean)
			.join(' ');
	}
</script>

<PageStatus state={pageState(query)} label="Numbers">
	{#snippet children(view)}
		<p class="note">
			The line is the median of each poll. It breaks where every probe was lost, and where nothing
			was measured. In <b>Smoke</b> its colour says how many probes were lost, and a tick on the
			line “loss” grows with them. The whole height there means no answer. The grey around it is the
			spread of the probes, darker where they lie closer together. In a long window it goes from the
			lowest to the highest median. In <b>Line</b> the bars are lost probes, on the axis at the right.
			A break is never zero.
		</p>
		{#each view.positions as p (p.collector_id)}
			<p class="note" data-testid="counts-{p.position}">
				From {p.position}: {counted(p, view.window.timezone)}
			</p>
		{/each}
		<GraphDetails
			graphs={[
				{
					key: 'delay',
					title: 'Delay',
					series: view.positions.flatMap((p) => [p.median, p.loss, p.jitter]),
					unit: view.rtt_unit,
					unitFor: (s) => (s.metric === 'loss_pct' ? view.loss_unit : view.rtt_unit),
					window: view.window,
					notes: view.notes,
					truncated: view.truncated,
					exports
				}
			]}
		/>
	{/snippet}
</PageStatus>

<style>
	.note {
		margin: 0.3rem 0;
		font-size: 0.87rem;
	}
</style>
