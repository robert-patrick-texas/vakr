<!--
@component
The chosen devices in the table of the overview and of a site's page, each with its ping over the page's
window, the worst first (Appendix E.63 #4, #18, #31; ICMP-009, MPOS-008, WEB-T09).

The rows are `DeviceLine`: the same state, loss, delay and strips as everywhere. Here the strips cover the
window of the page and show the collectors that were chosen. A device keeps its last answer until the new
one is there.

Example: `<Strips devices={shown} who={collectors} />`
-->
<script lang="ts">
	import { createQueries, createQuery } from '@tanstack/svelte-query';
	import type { DelayRow, DeviceRef, LatencyView } from '#lib/api/types.ts';
	import PingKey from '#lib/charts/PingKey.svelte';
	import StatePatterns from '#lib/charts/StatePatterns.svelte';
	import DeviceLine, { pingedOf } from '#lib/components/DeviceLine.svelte';
	import DeviceLinesHead from '#lib/components/DeviceLinesHead.svelte';
	import { frameOf } from '#lib/dashboards/page-frame.ts';
	import { inWindow } from '#lib/dashboards/window.ts';
	import { keepEach } from '#lib/query/keep.ts';
	import { latencyQuery } from '#lib/query/reads-page.ts';
	import { perRequest, pingsQuery } from '#lib/query/reads-sections.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import { NO_KIND } from '#lib/sites/groups.ts';

	interface Props {
		/** The devices of this part of the list, at most 24. */
		devices: DeviceRef[];
		who: string[];
		/** For half the width of the page. */
		brief?: boolean;
	}

	const { devices, who, brief = false }: Props = $props();
	/** Steps of a strip: 15 minutes of a day, as the lists have them (E.62 #3). */
	const STEPS = 96;
	const patterns = $props.id();
	const page = frameOf();
	const ids = $derived(devices.map((d) => d.device_id));
	const now = createQuery(() => latencyQuery(ids, page().moment));
	const pings = createQueries(() => ({
		queries: groupsOf(ids, perRequest(page().window) * 2).map((g) =>
			pingsQuery(g, page().window, STEPS)
		)
	}));
	const keepRows = keepEach<DelayRow>((row) => row.device_id);
	const keepPings = keepEach<LatencyView>((view) => view.device_id);
	const chosen = <T extends { positions: { collector_id: string }[] }>(of: T): T => ({
		...of,
		positions: of.positions.filter((p) => who.includes(p.collector_id))
	});
	const delays = $derived(
		new Map(
			keepRows('', ids, now.data?.rows ?? [], now.isPending || now.isError).map((r) => [
				r.device_id,
				chosen(r)
			])
		)
	);
	const history = $derived(
		new Map(
			keepPings(
				'',
				ids,
				pings.flatMap((q) => q.data ?? []),
				pings.some((q) => q.isPending || q.isError)
			).map((v) => [v.device_id, chosen(inWindow(v, page()))])
		)
	);
	const pinged = $derived(pingedOf(pings));
	const moment = $derived(new Date(page().moment));
	/** Such as `24 h`; a window of the past has no such words. */
	const time = $derived(page().preset?.replace(/(\d+)/, '$1 ') ?? null);
</script>

<StatePatterns id={patterns} />
{#if brief}<p class="key"><PingKey {patterns} /></p>{/if}
<div class="table-wrap">
	<table class="density-compact">
		<caption class="sr-only">Devices with their ping over the window</caption>
		<DeviceLinesHead {patterns} {brief} time={time ? `Last ${time}` : 'Ping'} />
		<tbody>
			{#each devices as d (d.device_id)}
				<DeviceLine
					id={d.device_id}
					name={d.name}
					status={d.status ?? null}
					since={d.status_since ?? null}
					about={(d.kind ?? NO_KIND).replaceAll('-', ' ')}
					site={{
						site_id: d.site_id,
						name: d.site_name ?? 'No site',
						region: d.region ?? null
					}}
					now={moment}
					delay={delays.get(d.device_id)}
					ping={history.get(d.device_id)}
					time={time ?? 'the window'}
					live={page().preset !== null}
					wide={!brief}
					{brief}
					{pinged}
					{patterns}
				/>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.key {
		margin: 0;
	}
	table {
		font-size: 0.93em;
	}
</style>
