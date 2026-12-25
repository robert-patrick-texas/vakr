<!--
@component
Top utilization and top errors on a kiosk display (DASH-003, DASH-004, UI-013).

Ten rows of each ranking for the kiosk's window, side by side on one screen from 1366 x 768 up (E.62 #30).
Two requests per refresh (DASH-T06). The
freshness line names the older of the two answers.

Example: `<KioskRankings settings={{ refreshMs: null, window: '1h' }} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { rankingReads, type BoardSettings } from './boards.ts';
	import { BOARD_TITLES, type RotationPosition } from '#lib/state/kiosk.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import RankingTables from '#lib/components/RankingTables.svelte';
	import KioskHeader from './KioskHeader.svelte';
	import WallList from './WallList.svelte';
	import WallScreen from './WallScreen.svelte';

	interface Props {
		settings: BoardSettings;
		position?: RotationPosition | null;
		paused?: boolean;
		onPause?: () => void;
	}

	const { settings, position = null, paused = false, onPause }: Props = $props();
	const utilization = createQuery(() => rankingReads(settings)[0]);
	const errors = createQuery(() => rankingReads(settings)[1]);
	const util = $derived(
		pageState(utilization, { partial: (d) => completenessNotes(d, 'utilization ranking') })
	);
	const errs = $derived(
		pageState(errors, { partial: (d) => completenessNotes(d, 'error ranking') })
	);
	const oldest = $derived(
		utilization.dataUpdatedAt > 0 && errors.dataUpdatedAt > 0
			? Math.min(utilization.dataUpdatedAt, errors.dataUpdatedAt)
			: 0
	);
</script>

<WallScreen>
	<KioskHeader
		title={BOARD_TITLES.rankings}
		updatedAt={oldest}
		refreshMs={rankingReads(settings)[0].refetchInterval}
		{position}
		{paused}
		{onPause}
	/>
	<div class="wall-pair">
		<section class="card t-panel" aria-label="Top utilization">
			<PageStatus state={util} label="Utilization ranking">
				{#snippet children(v)}
					<WallList noun="interface"><RankingTables kind="utilization" view={v} /></WallList>
				{/snippet}
			</PageStatus>
		</section>
		<section class="card t-panel" aria-label="Top errors">
			<PageStatus state={errs} label="Error ranking">
				{#snippet children(v)}
					<WallList noun="interface"><RankingTables kind="errors" view={v} /></WallList>
				{/snippet}
			</PageStatus>
		</section>
	</div>
</WallScreen>

<style>
	/* Side by side on a screen of 1366 px, one above the other on a narrower one. */
	.wall-pair {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(100%, 36rem), 1fr));
		gap: 0.6rem;
		min-height: 0;
		/* The ten rows of each ranking fit a screen of 768 px, and are larger on a higher one. */
		font-size: clamp(0.9rem, 2.1vh, 1.2rem);
		line-height: 1.3;
	}
	.wall-pair :global(tbody td) {
		padding-block: 0.15em;
	}
	.wall-pair > .card {
		display: flex;
		flex-direction: column;
		min-width: 0;
		min-height: 0;
	}
	.card > :global(.wall-list) {
		flex: 1;
	}
</style>
