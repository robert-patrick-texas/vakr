<!--
@component
Health: vakr's own health (12.1, UI-001, OBS-001, OBS-003; WEB-T07; E.45 #44).

Each polling position with its latest health report, report age, and spool
use, and the API's own components (databases, sign-in keys) with reasons.
A collector without a recent report is shown as unavailable in words; its
devices are not declared down (invariant 2). A collector on this node that
is not healthy says why beside its state (E.44). The recent problems
follow, for every role, and the checks of `vakr check health` for admins
(E.44 #18, E.45 #45). Then the
performance part: graphs over 1 h, 24 h or 7 d of the collector's CPU and
memory against the host's, event-loop lag, polls late and missed, and spool
use, with the slowest devices and the API's slowest requests (E.45). A gap
in the data is drawn as a gap, never as zero.
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { isAdmin, masterZone } from '#lib/api/session.svelte.ts';
	import { formatZoned } from '#lib/format/time.ts';
	import {
		collectorsQuery,
		healthQuery,
		perfQuery,
		troubleQuery
	} from '#lib/query/reads-catalog.ts';
	import TimeSeriesChart from '#lib/charts/TimeSeriesChart.svelte';
	import ChecksTable from '#lib/components/ChecksTable.svelte';
	import TroubleTable from '#lib/components/TroubleTable.svelte';
	import { devicesHref } from '#lib/links.ts';
	import { ADMIN_STATE_LABELS } from '#lib/state/filters.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import ReadingText from '#lib/components/ReadingText.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';

	const collectors = createQuery(() => collectorsQuery());
	const health = createQuery(() => healthQuery());
	const trouble = createQuery(() => troubleQuery());
	const RANGES = [
		['1h', '1 h'],
		['24h', '24 h'],
		['7d', '7 d']
	] as const;
	const TITLES: Record<string, string> = {
		cpu: 'CPU (percent)',
		memory: 'Memory',
		lag: 'Event-loop lag',
		polls: 'Polls late and missed',
		spool: 'Spool use (percent)'
	};
	let range = $state<'1h' | '24h' | '7d'>('1h');
	const perf = createQuery(() => perfQuery(range));
	// A collector's reasons, keyed by its ID and state: an old report (a crash) never explains a newer state.
	const reasons = $derived(
		new Map(
			(trouble.data?.collectors ?? []).map((c) => [
				`${c.collector_id} ${c.state}`,
				c.reasons.join('; ')
			])
		)
	);

	/**
	 * Colour, icon, and words for a collector's state.
	 *
	 * @param value - `healthy`, `degraded`, `overloaded`, `unavailable`, or `null` (no report).
	 * @returns Badge properties.
	 */
	function badge(value: unknown): { color: 'green' | 'amber' | 'red'; icon: string } {
		if (value === 'healthy') return { color: 'green', icon: '✔' };
		if (value === 'unavailable') return { color: 'red', icon: '✖' };
		return { color: 'amber', icon: value === null ? '?' : '▲' };
	}
</script>

<svelte:head><title>Health · vakr</title></svelte:head>

<h1>Health</h1>
<p class="muted">
	This page is about vakr itself. A collector problem makes device states uncertain; it never marks
	a device down.
</p>

<section aria-labelledby="c-h">
	<h2 id="c-h">Collectors</h2>
	<PageStatus
		state={pageState(collectors, { isEmpty: (d) => d.items.length === 0 })}
		label="Collectors"
		emptyText="No collector has registered yet. Start vakr-collector."
	>
		{#snippet children(d)}
			<div class="table-wrap">
				<table>
					<caption class="sr-only">Collectors</caption>
					<thead>
						<tr>
							<th scope="col">Position</th>
							<th scope="col">State</th>
							<th scope="col">Last report</th>
							<th scope="col">Spool use</th>
							<th scope="col">Enabled</th>
							<th scope="col">Devices</th>
						</tr>
					</thead>
					<tbody>
						{#each d.items as c (c.id)}
							{const b = $derived(badge(c.health?.state.value ?? null))}
							{const why = $derived(
								c.health ? reasons.get(`${c.id} ${c.health.state.value}`) : undefined
							)}
							<tr data-collector={c.position}>
								<th scope="row">{c.position} <span class="muted">({c.name})</span></th>
								<td>
									<StatusBadge
										small
										color={b.color}
										icon={b.icon}
										label={c.health
											? c.health.state.value === null
												? (c.health.state.reason ?? 'no report')
												: c.health.state.text
											: 'no health report yet'}
									/>
									{#if why}
										<span class="reasons" data-testid="reasons">{why}</span>
									{/if}
								</td>
								<td>
									{#if c.health}<ReadingText reading={c.health.age} /> ago{:else}—{/if}
								</td>
								<td>
									{#if c.health}<ReadingText reading={c.health.spool} />{:else}—{/if}
								</td>
								<td>{c.enabled ? 'yes' : 'no'}</td>
								<td><a href={devicesHref({ collector: c.id })}>Devices it has seen</a></td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/snippet}
	</PageStatus>
</section>

<section aria-labelledby="api-h">
	<h2 id="api-h">vakr-api</h2>
	<PageStatus state={pageState(health)} label="API health">
		{#snippet children(h)}
			<p>
				State: <strong>{h.status}</strong>{#if h.version}; release {h.version}{/if}{#if h.started_at};
					running since {formatZoned(h.started_at, masterZone())}{/if}.
			</p>
			<ul>
				{#each h.checks as check (check.name)}
					<li>
						<strong>{check.name}</strong>: {check.status}{check.detail ? ` — ${check.detail}` : ''}
					</li>
				{/each}
			</ul>
		{/snippet}
	</PageStatus>
</section>

<TroubleTable />
{#if isAdmin()}
	<ChecksTable />
{/if}

<section aria-labelledby="perf-h">
	<h2 id="perf-h">Performance</h2>
	<div class="ranges" role="group" aria-label="Range">
		{#each RANGES as [key, text] (key)}
			<button type="button" aria-pressed={range === key} onclick={() => (range = key)}>
				{text}
			</button>
		{/each}
	</div>
	<PageStatus state={pageState(perf)} label="Performance">
		{#snippet children(p)}
			<div class="graphs">
				{#each p.graphs as g (g.kind)}
					<figure data-graph={g.kind}>
						<figcaption>{TITLES[g.kind] ?? g.kind}</figcaption>
						<TimeSeriesChart view={g} height={200} showReferences={g.kind === 'memory'} />
					</figure>
				{/each}
			</div>
			<h3 id="slow-d">Slowest devices</h3>
			<p class="muted">The latest poll of each polled device, from its start to its end.</p>
			<div class="table-wrap">
				<table aria-labelledby="slow-d" data-testid="slowest-devices">
					<thead>
						<tr>
							<th scope="col">Device</th>
							<th scope="col">State</th>
							<th scope="col">Position</th>
							<th scope="col">Poll time</th>
							<th scope="col">Ended</th>
						</tr>
					</thead>
					<tbody>
						{#each p.devices as d (d.device_id + d.position)}
							<tr>
								<th scope="row"><a href="/devices/{d.device_id}">{d.name}</a></th>
								<td>{ADMIN_STATE_LABELS[d.state as keyof typeof ADMIN_STATE_LABELS] ?? d.state}</td>
								<td>{d.position}</td>
								<td>{d.seconds.toFixed(2)} s</td>
								<td>{formatZoned(d.at, masterZone())}</td>
							</tr>
						{:else}
							<tr><td colspan="5">No poll has ended yet.</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
			<h3 id="slow-r">Slowest requests</h3>
			<p class="muted">The slowest answers of this API in the last 24 hours, by route group.</p>
			<div class="table-wrap">
				<table aria-labelledby="slow-r" data-testid="slowest-requests">
					<thead>
						<tr>
							<th scope="col">Group</th>
							<th scope="col">Method</th>
							<th scope="col">Status</th>
							<th scope="col">Time</th>
							<th scope="col">When</th>
						</tr>
					</thead>
					<tbody>
						{#each p.requests as r, i (i)}
							<tr>
								<th scope="row">{r.group}</th>
								<td>{r.method}</td>
								<td>{r.status}</td>
								<td>{r.seconds.toFixed(3)} s</td>
								<td>{formatZoned(r.at, masterZone())}</td>
							</tr>
						{:else}
							<tr><td colspan="5">No request yet.</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/snippet}
	</PageStatus>
</section>

<style>
	.ranges {
		display: flex;
		gap: 0.4rem;
		margin-bottom: 0.6rem;
	}
	.ranges button[aria-pressed='true'] {
		font-weight: 700;
	}
	.graphs {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(22rem, 1fr));
		gap: 1rem;
	}
	figure {
		margin: 0;
	}
</style>
