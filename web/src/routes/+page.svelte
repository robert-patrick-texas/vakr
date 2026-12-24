<!--
@component
The authenticated overview (12.2, UI-008, UI-009; Appendix E.62 #1 to #7).

The counts by state stand first. Under them the devices in trouble by name, or
every site as squares: a switch on the page, kept in this browser and in the
address. Then come the WAN circuits, those that are down first and then the
fullest, the high-priority interfaces, the top utilization and errors for the
chosen window, the recent events, vakr's own health, and the quick filters. It
refreshes every 30 s in place. Telemetry or collector trouble shows as a partial
state; it never turns into devices being down (UI-014, UI-015).
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import type { RankingWindow } from '#lib/api/types.ts';
	import { query as qs, devicesHref } from '#lib/links.ts';
	import { overviewQuery } from '#lib/query/reads.ts';
	import { siteSummariesQuery } from '#lib/query/reads-sites.ts';
	import { asChoice, keepChoice, keptChoice } from '#lib/state/choice.ts';
	import { completenessNotes, healthNotes, noteOf, pageState } from '#lib/state/page-state.ts';
	import BrowsePart from '#lib/components/BrowsePart.svelte';
	import EventFeeds from '#lib/components/EventFeeds.svelte';
	import FirstRows from '#lib/components/FirstRows.svelte';
	import HealthPanel from '#lib/components/HealthPanel.svelte';
	import InterfaceTable from '#lib/components/InterfaceTable.svelte';
	import OpenPart from '#lib/components/OpenPart.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import RankingTables from '#lib/components/RankingTables.svelte';
	import SiteBoard from '#lib/components/SiteBoard.svelte';
	import StateFigures from '#lib/components/StateFigures.svelte';
	import TroubleNames from '#lib/components/TroubleNames.svelte';
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';

	const WINDOWS: RankingWindow[] = ['15m', '1h', '6h', '24h'];
	const VIEWS = [
		['names', 'Names'],
		['squares', 'Squares']
	] as const;
	type View = (typeof VIEWS)[number][0];
	const VIEW_KEY = 'vakr.overview';
	const NAMES = VIEWS.map(([v]) => v);

	const window = $derived(asChoice(page.url.searchParams.get('window'), WINDOWS) ?? '15m');
	let kept = $state<View>(keptChoice(VIEW_KEY, NAMES, 'names'));
	const view = $derived(asChoice(page.url.searchParams.get('view'), NAMES) ?? kept);
	const query = createQuery(() => overviewQuery(window));
	const sites = createQuery(() => siteSummariesQuery());
	const board = $derived(pageState(sites, { partial: (d) => completenessNotes(d, 'devices') }));
	const shown = $derived(
		pageState(query, {
			partial: (d) => [
				...healthNotes(d.health),
				...completenessNotes(d.top_utilization, 'utilization ranking'),
				...completenessNotes(d.top_errors, 'error ranking')
			]
		})
	);

	/** The part of the address that changes. */
	type Change = { view?: View; window?: RankingWindow };

	/**
	 * Change the view or the window, and keep the other in the address.
	 *
	 * @param next - What changes.
	 */
	function navigate(next: Change): void {
		const now = {
			window: page.url.searchParams.get('window'),
			view: page.url.searchParams.get('view')
		};
		void goto(`/${qs({ ...now, ...next })}`, { replace: true, reset: false });
	}
</script>

<svelte:head><title>Overview · vakr</title></svelte:head>

<div class="head">
	<h1>Overview</h1>
	{#if query.data}
		{const c = $derived(query.data.devices.counts)}
		<p class="buckets" data-testid="buckets">
			<a href={devicesHref({ bucket: ['attention'] })}>Attention: <b>{c.attention}</b></a>
			<a href={devicesHref({ bucket: ['active'] })}>Active: <b>{c.active}</b></a>
			<a href={devicesHref({ bucket: ['offline'] })}>Offline/Retired: <b>{c.offline}</b></a>
			<span class="muted">
				of {query.data.devices.total}{query.data.devices.truncated ? ' (truncated)' : ''}
			</span>
		</p>
	{/if}
	<ViewSwitch
		label="View"
		choices={VIEWS}
		value={view}
		onChoose={(next) => {
			kept = next;
			keepChoice(VIEW_KEY, next);
			navigate({ view: next });
		}}
	/>
</div>
<PageStatus state={shown} label="Overview">
	{#snippet children(o)}
		<StateFigures overview={o} />

		<section aria-labelledby="devices-h">
			<h2 id="devices-h">{view === 'names' ? 'Needs attention' : 'Devices by site'}</h2>
			<PageStatus state={board} label="Sites">
				{#snippet children(d)}
					{#if view === 'names'}<TroubleNames view={d} />{:else}<SiteBoard view={d} />{/if}
				{/snippet}
			</PageStatus>
		</section>

		<section aria-labelledby="wan-h">
			<h2 id="wan-h">WAN circuits, fullest first</h2>
			<FirstRows rows={o.wan.rows} total={o.wan.total} noun="WAN circuits" href="/wan">
				{#snippet children(rows)}
					<InterfaceTable caption="WAN circuits" hideCaption {rows} compact showDevice />
				{/snippet}
			</FirstRows>
		</section>

		<section aria-labelledby="hp-h">
			<h2 id="hp-h">High-priority interfaces</h2>
			<FirstRows
				rows={o.high_priority.rows}
				total={o.high_priority.total}
				noun="high-priority interfaces"
				href="/high-priority"
			>
				{#snippet children(rows)}
					<InterfaceTable
						caption="High-priority interfaces"
						hideCaption
						{rows}
						compact
						showDevice
					/>
				{/snippet}
			</FirstRows>
		</section>

		<section aria-labelledby="top-h">
			<div class="row">
				<h2 id="top-h">Top utilization and errors</h2>
				<div class="row" role="group" aria-label="Ranking window">
					{#each WINDOWS as w (w)}
						<button
							type="button"
							aria-pressed={w === window}
							onclick={() => navigate({ window: w })}
						>
							{w}
						</button>
					{/each}
				</div>
				<a href="/rankings?window={window}">Full rankings</a>
			</div>
			<div class="grid wide">
				<div class="card t-panel">
					<RankingTables kind="utilization" view={o.top_utilization} />
				</div>
				<div class="card t-panel"><RankingTables kind="errors" view={o.top_errors} /></div>
			</div>
		</section>

		<div class="grid wide">
			<EventFeeds feeds={o.events} zone={o.top_utilization.window.timezone} />
			<section class="card t-panel" aria-labelledby="health-h">
				<h2 id="health-h">Collectors, spool, and databases</h2>
				<HealthPanel health={o.health} />
				<p><a href="/health">Collector details</a></p>
			</section>
		</div>

		<div class="parts">
			{#if view === 'squares'}
				<OpenPart
					title="Needs attention, by name"
					note={noteOf(board, (d) => `${d.counts.attention} devices`)}
				>
					<PageStatus state={board} label="Sites">
						{#snippet children(d)}<TroubleNames view={d} />{/snippet}
					</PageStatus>
				</OpenPart>
			{/if}
			<BrowsePart filters={o.filters} />
		</div>
	{/snippet}
</PageStatus>

<style>
	.head {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 1.2rem;
		align-items: center;
	}
	.head h1 {
		margin: 0;
	}
	.head > :global(:last-child) {
		margin-left: auto;
	}
	.buckets {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 0.9rem;
		margin: 0;
		font-size: 0.93rem;
	}
	section h2 {
		margin: 0.7rem 0 0.25rem;
	}
	.wide {
		grid-template-columns: repeat(auto-fill, minmax(min(32rem, 100%), 1fr));
		margin-top: 0.5rem;
	}
	.card h2 {
		margin-top: 0;
	}
	[role='group'] button {
		padding: 0.15rem 0.55rem;
	}
	.parts {
		margin-top: 1rem;
	}
</style>
