<!--
@component
The overview on a kiosk display: one screen, and never a scroll (12.2, UI-008, UI-013; Appendix E.62
#26 and #27).

The counts by state stand first, then the devices in trouble by name, or every site as squares with
`view=squares`; the WAN circuits; the high-priority interfaces; the top use and errors for the kiosk's
window; the newest events; and vakr's own health. Each block shows as many rows as fit, the worst first,
and says how many more there are. Names are plain text, and the quick filters are left out, because nobody
navigates a wall display. Two requests per refresh (DASH-T06); a failed refresh keeps the data with a stale
note (UI-015).

Example: `<KioskOverview settings={{ refreshMs: null, window: '15m', view: 'names' }} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { overviewRead, sitesRead, type BoardSettings } from './boards.ts';
	import { BOARD_TITLES, type RotationPosition } from '#lib/state/kiosk.ts';
	import { completenessNotes, healthNotes, noteOf, pageState } from '#lib/state/page-state.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import SiteBoard from '#lib/components/SiteBoard.svelte';
	import StateFigures from '#lib/components/StateFigures.svelte';
	import KioskHeader from './KioskHeader.svelte';
	import WallBlock from './WallBlock.svelte';
	import WallEvents from './WallEvents.svelte';
	import WallNames from './WallNames.svelte';
	import WallPorts from './WallPorts.svelte';
	import WallRanking from './WallRanking.svelte';

	interface Props {
		settings: BoardSettings;
		position?: RotationPosition | null;
		paused?: boolean;
		onPause?: () => void;
	}

	const { settings, position = null, paused = false, onPause }: Props = $props();
	const query = createQuery(() => overviewRead(settings));
	const sites = createQuery(() => sitesRead(settings));
	const board = $derived(pageState(sites));
	const shown = $derived(
		pageState(query, {
			partial: (d) => [
				...healthNotes(d.health),
				...completenessNotes(d.top_utilization, 'utilization ranking'),
				...completenessNotes(d.top_errors, 'error ranking'),
				...(sites.isError ? ['The sites could not be read again.'] : [])
			]
		})
	);
</script>

<div class="wall">
	<KioskHeader
		title={BOARD_TITLES.overview}
		updatedAt={query.dataUpdatedAt}
		refreshMs={overviewRead(settings).refetchInterval}
		{position}
		{paused}
		{onPause}
	/>
	<PageStatus state={shown} label="Overview">
		{#snippet children(o)}
			<StateFigures overview={o} />
			<div class="blocks">
				<div class="upper">
					{#if board.kind !== 'ready'}
						<WallBlock title="Devices by site"><p>{noteOf(board, () => '')}</p></WallBlock>
					{:else if settings.view === 'squares'}
						<WallBlock title="Devices by site" of="sites" testid="wall-devices">
							<SiteBoard view={board.data} />
						</WallBlock>
					{:else}
						<WallNames view={board.data} />
					{/if}
					<WallPorts
						title="WAN circuits, fullest first"
						rows={o.wan.rows}
						total={o.wan.total}
						circuits
					/>
				</div>
				<div class="lower">
					<WallPorts
						title="High-priority interfaces"
						rows={o.high_priority.rows}
						total={o.high_priority.total}
					/>
					<WallRanking kind="utilization" view={o.top_utilization} />
					<WallRanking kind="errors" view={o.top_errors} />
					<WallEvents feeds={o.events} health={o.health} zone={o.top_utilization.window.timezone} />
				</div>
			</div>
		{/snippet}
	</PageStatus>
</div>

<style>
	/* One screen: the kiosk layout gives this the height of the window (E.62 #26). The type grows with
	   the screen, so that it can be read from across a room. */
	.wall {
		display: flex;
		flex: 1;
		flex-direction: column;
		min-height: 0;
		overflow: hidden;
		font-size: clamp(0.9rem, 1.65vh, 1.6rem);
	}
	.wall :global(table) {
		font-size: 1em;
	}
	.wall > :global(*) {
		flex: none;
	}
	.wall > .blocks {
		display: flex;
		flex: 1;
		flex-direction: column;
		gap: 0.5em;
		min-height: 0;
	}
	.upper,
	.lower {
		display: grid;
		flex: 1;
		gap: 0.5em;
		min-height: 0;
	}
	.upper {
		flex-grow: 1.4;
		grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
	}
	.lower {
		grid-template-columns: minmax(0, 1.7fr) minmax(0, 1.05fr) minmax(0, 1.05fr) minmax(0, 1.15fr);
	}
	.upper > :global(*),
	.lower > :global(*) {
		min-height: 0;
	}
</style>
