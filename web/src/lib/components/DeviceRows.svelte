<!--
@component
The devices of a site as a table, in which a press opens a device in its place (UI-005, UI-009, MPOS-008;
Appendix E.62 #9, #10 and #14).

Each row has the state in few words, the name with its address, the loss and the delay from each
collector, since when it is Down, and the last 24 hours of its pings. Only the rows in sight ask for
those, 24 devices to a request.

Example: `<DeviceRows {groups} {chosen} {params} onChoose={pick} isOpen={…} onToggle={…} />`
-->
<script lang="ts">
	import { createQueries } from '@tanstack/svelte-query';
	import type { DeviceRow } from '#lib/api/types.ts';
	import PingKey from '#lib/charts/PingKey.svelte';
	import StatePatterns from '#lib/charts/StatePatterns.svelte';
	import { STRIPS_PER_REQUEST, dayPingsQuery, delaysQuery } from '#lib/query/reads-sites.ts';
	import type { GraphParams } from '#lib/query/reads-history.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import type { DeviceGroup } from '#lib/sites/groups.ts';
	import DeviceGlance from './DeviceGlance.svelte';
	import DeviceLine from './DeviceLine.svelte';
	import GroupLine from './GroupLine.svelte';

	const COLUMNS = 5;

	interface Props {
		groups: DeviceGroup[];
		/** The UUID of the device that is open. */
		chosen: string | null;
		/** The time range of the graphs. */
		params: GraphParams;
		onChoose: (id: string | null) => void;
		isOpen: (group: DeviceGroup) => boolean;
		onToggle: (group: DeviceGroup) => void;
		shownOf: (group: DeviceGroup) => number;
		onMore: (group: DeviceGroup) => void;
	}

	const { groups, chosen, params, onChoose, isOpen, onToggle, shownOf, onMore }: Props = $props();
	const patterns = $props.id();
	const now = $derived((void groups, new Date()));
	// By name: another order of the same devices asks for nothing.
	const ids = $derived(
		groups
			.flatMap((g) => (isOpen(g) ? g.rows.slice(0, shownOf(g)) : []))
			.map((r) => r.device_id)
			.sort()
	);
	const delays = createQueries(() => ({
		queries: groupsOf(ids, 100).map((some) => delaysQuery(some))
	}));
	const pings = createQueries(() => ({
		queries: groupsOf(ids, STRIPS_PER_REQUEST).map((some) => dayPingsQuery(some))
	}));
	const delayOf = $derived(
		new Map(delays.flatMap((q) => q.data?.rows ?? []).map((r) => [r.device_id, r]))
	);
	const pingOf = $derived(
		new Map(pings.flatMap((q) => q.data?.devices ?? []).map((v) => [v.device_id, v]))
	);
	const failed = $derived(pings.some((q) => q.isError && !q.data));
</script>

{#snippet device(r: DeviceRow)}
	{const open = $derived(r.device_id === chosen)}
	<DeviceLine
		id={r.device_id}
		name={r.name}
		status={r.status}
		since={r.status_since}
		about={r.address}
		{now}
		delay={delayOf.get(r.device_id)}
		ping={pingOf.get(r.device_id)}
		{failed}
		{patterns}
	>
		{#snippet title()}
			<button
				type="button"
				class="name"
				title={r.name}
				aria-expanded={open}
				onclick={() => onChoose(open ? null : r.device_id)}
			>
				<span aria-hidden="true">{open ? '▾' : '▸'}{r.key_device ? ' ★' : ''}</span>
				{#if r.key_device}<span class="sr-only">Key device</span>{/if}
				{r.name}
			</button>
		{/snippet}
	</DeviceLine>
	{#if open}
		<tr class="inside"><td colspan={COLUMNS}><DeviceGlance row={r} {params} /></td></tr>
	{/if}
{/snippet}

<StatePatterns id={patterns} />
<div class="table-wrap">
	<table class="density-compact" data-testid="device-rows">
		<caption class="sr-only">Devices of the site</caption>
		<thead>
			<tr>
				<th scope="col">State</th>
				<th scope="col">Device</th>
				<th scope="col" class="num">Loss / delay</th>
				<th scope="col">Since</th>
				<th scope="col">Last 24 h <PingKey {patterns} /></th>
			</tr>
		</thead>
		<tbody>
			{#each groups as g (g.key)}
				{#if g.title !== null}
					<tr class="group">
						<td colspan={COLUMNS}>
							<GroupLine group={g} open={isOpen(g)} onToggle={() => onToggle(g)} />
						</td>
					</tr>
				{:else if g.heading}
					<tr><td colspan={COLUMNS} class="muted small">{g.heading}</td></tr>
				{/if}
				{#if isOpen(g)}
					{#each g.rows.slice(0, shownOf(g)) as r (r.device_id)}{@render device(r)}{/each}
					{#if g.rows.length > shownOf(g)}
						<tr>
							<td colspan={COLUMNS}>
								<button type="button" onclick={() => onMore(g)}>
									Show more of {g.rows.length - shownOf(g)}
								</button>
							</td>
						</tr>
					{/if}
				{/if}
			{/each}
		</tbody>
	</table>
</div>

<style>
	table {
		font-size: 0.93em;
	}
	.group td {
		padding: 0;
	}
	.small {
		font-size: 0.87em;
	}
	/* One line, whole up to about 45 characters, as a device's name in every list (E.59 #4). */
	.name {
		max-width: 26em;
		min-height: 24px;
		padding: 0;
		overflow: hidden;
		border: 0;
		background: none;
		color: var(--ink-link);
		text-align: left;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.inside > td {
		padding: 0.5rem 0.8rem 0.8rem;
		background: var(--surface-alt);
	}
</style>
