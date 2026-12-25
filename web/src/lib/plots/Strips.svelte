<!--
@component
The chosen devices in a table, each with its ping over the window as a strip, the worst first
(Appendix E.63 #4, #18; ICMP-009, MPOS-008, WEB-T09).

One line of strips for each collector, never joined. A step has a shape as well as a colour: some
loss is half as high, no answer is full, and what was not measured is empty with a dashed edge. The
words of the strip stand in its label.

Example: `<Strips devices={shown} who={collectors} />`
-->
<script lang="ts">
	import { createQueries, createQuery } from '@tanstack/svelte-query';
	import type { DelayPosition, DelayRow, DeviceRef, LatencyView } from '#lib/api/types.ts';
	import { pingStretches, stripWords } from '#lib/charts/ping.ts';
	import { placeOf, timeSpan } from '#lib/charts/plot-area.ts';
	import DeviceName from '#lib/components/DeviceName.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { frameOf } from '#lib/dashboards/page-frame.ts';
	import { inWindow } from '#lib/dashboards/window.ts';
	import { keepEach } from '#lib/query/keep.ts';
	import { latencyQuery } from '#lib/query/reads-page.ts';
	import { perRequest, pingsQuery } from '#lib/query/reads-sections.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import { msText } from './marks.ts';

	interface Props {
		/** The devices of this part of the list, at most 24. */
		devices: DeviceRef[];
		who: string[];
	}

	const { devices, who }: Props = $props();
	/** Steps of a strip: 20 minutes of a day. */
	const STEPS = 72;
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
	/** A device keeps its own last answer until the new one is there. */
	const rows = $derived(keepRows('', ids, now.data?.rows ?? [], now.isPending || now.isError));
	const history = $derived(
		keepPings(
			'',
			ids,
			pings.flatMap((q) => q.data ?? []),
			pings.some((q) => q.isPending || q.isError)
		)
	);
	const reading = $derived(now.isPending ? '…' : '—');

	/**
	 * What the collectors see of a device now.
	 *
	 * @param id - The device.
	 * @returns One view for each collector that is drawn.
	 */
	function seen(id: string): DelayPosition[] {
		const row = rows.find((r) => r.device_id === id);
		return (row?.positions ?? []).filter((p) => who.includes(p.collector_id));
	}

	/**
	 * The strips of a device.
	 *
	 * @param view - Its pings, once they are there.
	 * @returns For each collector its name, its words and its parts.
	 */
	function strips(view: LatencyView | undefined) {
		if (!view) return [];
		const { window, positions } = inWindow(view, page());
		const span = timeSpan(window);
		return positions
			.filter((p) => who.includes(p.collector_id))
			.map((p) => {
				const stretches = pingStretches(p.loss, window);
				const input = { loss: p.loss, stretches, zone: page().zone, end: span[1] };
				const parts = stretches.map((s) => ({
					state: s.state,
					x: placeOf(s.start, span) ?? '0%',
					wide: `${Math.max(0.3, ((s.end - s.start) / (span[1] - span[0])) * 100).toFixed(3)}%`
				}));
				const words = stripWords({ ...input, live: window.preset !== null }, 'whole');
				return { id: p.collector_id, name: p.position, words, parts };
			});
	}
</script>

<div class="table-wrap">
	<table class="density-compact">
		<caption class="sr-only">Devices with their ping over the window</caption>
		<thead>
			<tr>
				<th scope="col">Device</th>
				<th scope="col">State</th>
				<th scope="col" class="num">Delay</th>
				<th scope="col" class="num">Loss</th>
				<th scope="col" class="strip">Ping</th>
			</tr>
		</thead>
		<tbody>
			{#each devices as d (d.device_id)}
				{const each = $derived(seen(d.device_id))}
				<tr>
					<th scope="row">
						<DeviceName id={d.device_id} name={d.name} />
						{#if d.site}<div class="muted small">{d.site}</div>{/if}
					</th>
					<td>
						{#if d.status}
							<StatusBadge
								narrow
								color={d.status.color}
								icon={d.status.icon}
								label={d.status.label}
							/>
						{:else}—{/if}
					</td>
					<td class="num">
						{#each each as p (p.collector_id)}<div>{msText(p.delay_ms)}</div>{:else}{reading}{/each}
					</td>
					<td class="num">
						{#each each as p (p.collector_id)}
							<div>{p.loss_percent === null ? '—' : `${Math.round(p.loss_percent)}%`}</div>
						{:else}{reading}{/each}
					</td>
					<td class="strip">
						{#each strips(history.find((v) => v.device_id === d.device_id)) as s (s.id)}
							<div class="line">
								<span class="muted small">{s.name}</span>
								<svg role="img" aria-label="Ping from {s.name}. {s.words}">
									{#each s.parts as part (part.x)}
										<rect
											class={part.state}
											x={part.x}
											width={part.wide}
											y={part.state === 'some' ? 7 : 1}
											height={part.state === 'some' ? 6 : 12}
										/>
									{/each}
								</svg>
							</div>
						{:else}
							<span class="muted small">
								{pings.some((q) => q.isPending) ? 'Loading…' : 'Not read'}
							</span>
						{/each}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.small {
		font-size: 0.85em;
		font-weight: 400;
	}
	.num {
		white-space: nowrap;
	}
	.strip {
		width: 45%;
		min-width: 7.5rem;
	}
	.line {
		display: grid;
		grid-template-columns: 3rem minmax(0, 1fr);
		align-items: center;
	}
	svg {
		display: block;
		width: 100%;
		height: 14px;
		overflow: hidden;
	}
	.answered {
		fill: color-mix(in srgb, var(--edge-good) 30%, var(--surface));
	}
	.some {
		fill: var(--edge-attention);
	}
	.none {
		fill: var(--edge-error);
	}
	.maintenance,
	.unmeasured {
		fill: var(--surface);
		stroke: var(--edge-neutral);
		stroke-dasharray: 2 2;
	}
</style>
