<!--
@component
The devices in trouble by name, the worst first (UI-005, UI-008, UI-014; Appendix E.62 #2 and #3).

Three or more devices of one site with the same fault are one line that opens; so are the devices that
nobody can judge, over all sites and last. Each device shows the loss and the delay as each collector
sees them, since when it is Down, and its pings of the last 24 hours. Those two come from reads of
their own, for the devices in sight alone. Without them the list stands, and a cell says why it is empty.
No line moves while a person is in the list.

A custom page gives the sites of the devices that it covers, how many lines stand there first, and its own
place in the trail. On a wall display nothing opens (UI-013; E.63 #31).

Example: `<TroubleNames view={answer} />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import { createQueries } from '@tanstack/svelte-query';
	import { SvelteSet } from 'svelte/reactivity';
	import type { SiteBoardView } from '#lib/api/types.ts';
	import PingKey from '#lib/charts/PingKey.svelte';
	import StatePatterns from '#lib/charts/StatePatterns.svelte';
	import { siteHref } from '#lib/links.ts';
	import { STRIPS_PER_REQUEST, dayPingsQuery, delaysQuery } from '#lib/query/reads-sites.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import { Held, Presence } from '#lib/sites/held.svelte.ts';
	import {
		lineSince,
		renewedLines,
		sameLines,
		troubleLines,
		type Placed,
		type ShownLine,
		type TroubleLine
	} from '#lib/sites/trouble.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { leavesTrail, type TrailRow } from '#lib/state/trail.ts';
	import DeviceLine, { pingedOf } from './DeviceLine.svelte';
	import DeviceLinesHead from './DeviceLinesHead.svelte';
	import Link from './Link.svelte';
	import OrderHeld from './OrderHeld.svelte';
	import SinceText from './SinceText.svelte';
	import StatusBadge from './StatusBadge.svelte';

	interface Props {
		view: Pick<SiteBoardView, 'sites' | 'generated_at'>;
		/** Lines at first, and how many more each press adds. */
		first?: number;
		/** For half the width of a page. */
		brief?: boolean;
		/** Where the list stands, for the steps on a device's page. */
		from?: { label: string; href: string };
	}

	const {
		view,
		first = STRIPS_PER_REQUEST,
		brief = false,
		from = { label: 'Devices in trouble', href: '/?view=names' }
	}: Props = $props();
	const wall = inKiosk();
	const patterns = $props.id();
	const open = new SvelteSet<string>();
	const there = new Presence();
	const list = new Held<ShownLine[]>(
		{
			fresh: () => troubleLines(view.sites),
			renewed: (held) => renewedLines(held, troubleLines(view.sites)),
			same: (a, b) => sameLines(a, b, (line) => open.has(line.key))
		},
		() => !wall && there.inside
	);
	const lines = $derived(list.value);
	/** Presses of "more". */
	let presses = $state(1);
	const most = $derived(first * presses);
	const shown = $derived(lines.slice(0, most));
	const now = $derived(new Date(view.generated_at));
	const visible = $derived(
		shown.flatMap((line) => (line.kind === 'device' || open.has(line.key) ? line.named : []))
	);
	const ids = $derived([...new Set(visible.map(({ row }) => row.device_id))]);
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
	const pinged = $derived(pingedOf(pings));

	/**
	 * Say what a line stands for, where it is not one device.
	 *
	 * @param line - The line.
	 * @returns Such as `8 devices`.
	 */
	const many = (line: TroubleLine) =>
		line.kind === 'rest'
			? `${line.count} more ${line.count === 1 ? 'device' : 'devices'}`
			: `${line.count} devices`;

	/**
	 * Open a line, or close it.
	 *
	 * @param key - The line.
	 */
	function toggle(key: string): void {
		if (!open.delete(key)) open.add(key);
	}
</script>

{#snippet device({ row, site, gone }: Placed, inside: boolean)}
	<DeviceLine
		{inside}
		{gone}
		id={row.device_id}
		name={row.name}
		status={row.status}
		since={row.status_since}
		about={row.kind.replaceAll('-', ' ')}
		{site}
		{brief}
		{now}
		delay={delayOf.get(row.device_id)}
		ping={pingOf.get(row.device_id)}
		{pinged}
		{patterns}
	/>
{/snippet}

{#snippet place(line: TroubleLine)}
	{#if line.kind === 'unknown'}
		at {line.sites} {line.sites === 1 ? 'site' : 'sites'}
	{:else if line.site.site_id === null}
		{line.site.name}
	{:else}
		<Link href={siteHref(line.site.site_id)}>{line.site.name}</Link>
	{/if}
{/snippet}

<StatePatterns id={patterns} />
{#if lines.length === 0}
	<p class="none" data-testid="no-trouble">Nothing needs attention.</p>
{:else}
	{#if brief}<p class="key"><PingKey {patterns} /></p>{/if}
	<div
		class="table-wrap"
		{@attach there.watch}
		{@attach leavesTrail('device', () => ({
			...from,
			rows: visible.map(({ row }): TrailRow => [row.device_id, row.name])
		}))}
	>
		<table class="density-compact" data-testid="trouble-names">
			<caption class="sr-only">Devices that need attention, the worst first</caption>
			<DeviceLinesHead {patterns} {brief} time="Last 24 h" />
			<tbody>
				{#each shown as line (line.key)}
					{#if line.kind === 'device'}
						{@render device({ row: line.row, site: line.site, gone: line.gone }, false)}
					{:else}
						<tr data-line={line.kind} class={{ gone: line.gone }}>
							<td><StatusBadge narrow {...line.state} color={line.state.color as 'red'} /></td>
							<td>
								<b>{many(line)}</b>{#if line.gone}<span class="muted">
										, not in the new list
									</span>{/if}
								<div class="muted small">
									{line.kind === 'unknown'
										? 'this says nothing of the devices'
										: line.kind === 'site'
											? 'one site, one cause?'
											: 'not named here'}
								</div>
								{#if brief}<div class="small">{@render place(line)}</div>{/if}
							</td>
							{#if !brief}
								<td>
									{@render place(line)}
									{#if line.kind !== 'unknown' && line.site.region}
										<div class="muted small">{line.site.region}</div>
									{/if}
								</td>
							{/if}
							<td class="num">—</td>
							{#if !brief}
								<td>
									<SinceText at={lineSince(line)} down={line.state.color === 'red'} {now} />
								</td>
							{/if}
							<td>
								{#if line.named.length > 0 && !wall}
									<button
										type="button"
										aria-expanded={open.has(line.key)}
										onclick={() => toggle(line.key)}
									>
										{open.has(line.key) ? 'Hide' : 'Show'}
										{line.named.length < line.count
											? `${line.named.length} of the ${line.count}`
											: `the ${line.count}`}<span class="sr-only">
											{` devices, ${line.state.label}`}
										</span>
									</button>
								{/if}
							</td>
						</tr>
						{#if open.has(line.key)}
							{#each line.named as one (one.row.device_id)}{@render device(one, true)}{/each}
						{/if}
					{/if}
				{/each}
			</tbody>
		</table>
	</div>
	{#if !wall}<OrderHeld {list} />{/if}
	{#if lines.length > most && wall}
		<p class="muted">And {some(lines.length - most, 'more line')}.</p>
	{:else if lines.length > most}
		<button type="button" onclick={() => (presses += 1)}>
			Show {Math.min(first, lines.length - most)} more of {some(lines.length - most, 'line')}
		</button>
	{/if}
{/if}

<style>
	.none {
		margin: 0.4rem 0;
	}
	.key {
		margin: 0;
	}
	.small {
		font-size: 0.85em;
	}
	td button {
		padding: 0.05rem 0.5rem;
		min-height: 24px;
	}
	table {
		font-size: 0.93em;
	}
	.gone {
		opacity: 0.6;
	}
</style>
