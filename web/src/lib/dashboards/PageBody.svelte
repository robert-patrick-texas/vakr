<!--
@component
The shared parts of a custom page around its sections: the range with the one slider, and what every section
reads (Appendix E.63 #6 to #8, #14; UI-010, MPOS-008).

The window ends at the time of the page's answer. A page without a graph over time has no slider. A wall
display has none either: nobody moves it. With two delay groups or more, the bar has the switch **Same scale**
(E.79).

Example: `<PageBody view={answer} stored {range} onRange={set}>{@render …}</PageBody>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { DashboardView } from '#lib/api/types.ts';
	import { LOSS_AXIS, PLOT_RIGHT } from '#lib/charts/plot-area.ts';
	import { setPlotRoom } from '#lib/charts/plot-room.ts';
	import TimeBar from '#lib/charts/TimeBar.svelte';
	import { knownZone } from '#lib/format/time.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { setPageCursor } from '#lib/state/page-cursor.svelte.ts';
	import type { GraphRange } from '#lib/state/range.ts';
	import { setFrame } from './page-frame.ts';
	import { setSameScale } from './same-scale.svelte.ts';
	import { pageWindow, rangeName, sliderStops } from './window.ts';

	interface Props {
		view: DashboardView;
		/** The answer is of a stored page, whose sections have a next part. */
		stored?: boolean;
		range: GraphRange;
		/** Hears a new range, and whether it was picked on a graph (E.77). */
		onRange?: ((range: GraphRange, picked: boolean) => void) | undefined;
		children: Snippet;
	}

	const { view, stored = false, range, onRange, children }: Props = $props();
	/** Kinds with a graph over time. */
	const TIMED = new Set<string>(['head', 'ping_strips', 'delay_graph', 'ping_graph', 'graph_numbers', 'interface_graphs', 'site_graphs', 'bands', 'combined', 'group_delay', 'pinned_interfaces']); // prettier-ignore
	/** Kinds with the loss axis at the right of the plot, for which every graph leaves room. */
	const WITH_LOSS = new Set<string>(['delay_graph', 'ping_strips']);
	const kiosk = inKiosk();
	const zone = $derived(knownZone(masterZone()) ? masterZone() : 'UTC');
	const window = $derived(pageWindow(range, view.generated_at));
	const kinds = $derived(view.widgets.map((w) => w.kind ?? ''));
	const timed = $derived(
		kinds.some((k) => TIMED.has(k)) ||
			view.widgets.some((w) => w.kind === 'devices' && w.look === 'strips')
	);
	const loss = $derived(kinds.some((k) => WITH_LOSS.has(k)));
	const scale = setSameScale(
		() => view.widgets.flatMap((w, n) => (w.kind === 'group_delay' ? [n] : [])),
		() => rangeName({ window, preset: range.preset })
	);
	setPageCursor();
	setPlotRoom(() => (loss ? LOSS_AXIS : PLOT_RIGHT));
	setFrame(() => ({
		window,
		preset: range.preset,
		zone,
		collectors: view.collectors,
		device: view.device,
		board: stored ? { id: view.dashboard_id, version: view.version } : null,
		position: view.position,
		collector: view.collector_id,
		unread: view.telemetry.value === 'ok' ? null : (view.telemetry.reason ?? view.telemetry.text),
		moment: view.generated_at
	}));
</script>

{#snippet together()}
	<button
		type="button"
		class="scale"
		title="Put all delay groups of this page on one scale"
		aria-pressed={scale.on}
		onclick={scale.turn}
	>
		Same scale
	</button>
{/snippet}

{#if timed && !kiosk && onRange}
	<div class="time">
		<TimeBar
			{range}
			{zone}
			times={sliderStops(window)}
			lossAxis={loss}
			onChange={onRange}
			children={scale.offered ? together : undefined}
		/>
	</div>
{/if}
{@render children()}

<style>
	/* As wide as the graphs in a section of the full width: the thumb stands on their mark. */
	.time {
		display: contents;
	}
	.time :global(.time-bar) {
		padding-inline: calc(0.8rem + 1px);
		margin-bottom: 0.4rem;
	}
	.scale {
		padding: 0.15rem 0.55rem;
		font-size: 0.87rem;
	}
</style>
