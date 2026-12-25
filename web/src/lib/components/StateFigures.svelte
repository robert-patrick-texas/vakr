<!--
@component
The network in one strip: devices by state, the age of the evidence, full circuits, and vakr itself
(12.2 items 1 and 6, UI-008; Appendix E.62 #7).

`StateStrip` has the states and the evidence. Here come the circuits that are full, and vakr itself, which
opens the Health page. A collector in trouble is named under "vakr itself", never as a device that is down.

Example: `<StateFigures {overview} />`
-->
<script lang="ts">
	import { FULL_USE_PCT, HIGH_USE_PCT } from '#lib/format/units.ts';
	import type { OverviewAnswer } from '#lib/query/reads.ts';
	import { healthNotes } from '#lib/state/page-state.ts';
	import Link from './Link.svelte';
	import StateStrip from './StateStrip.svelte';

	interface Props {
		overview: OverviewAnswer;
	}

	const { overview }: Props = $props();
	const full = $derived(
		overview.wan.rows.filter(({ current }) =>
			[current.in_util.value, current.out_util.value].some((v) => Number(v ?? 0) >= HIGH_USE_PCT)
		).length
	);
	const collectors = $derived(overview.health.collectors);
	const trouble = $derived(healthNotes(overview.health));
	const silent = $derived(collectors.filter((c) => c.state.value !== 'healthy'));
	const itself = $derived(
		silent.length > 0
			? `collector ${silent.map((c) => c.position).join(', ')}`
			: trouble.length > 0
				? 'a database'
				: `${collectors.length} ${collectors.length === 1 ? 'collector' : 'collectors'}`
	);
</script>

<StateStrip devices={overview.devices}>
	<div data-figure="Circuits over {HIGH_USE_PCT}%">
		<dt>Circuits over {HIGH_USE_PCT}%</dt>
		<dd class="value">
			<Link href="/wan">
				{full}{full === overview.wan.rows.length && overview.wan.total > full ? '+' : ''}
			</Link>
		</dd>
		<dd class="note" title="▲ from {HIGH_USE_PCT}% of the capacity, ■ from {FULL_USE_PCT}%">
			of {overview.wan.total}
		</dd>
	</div>
	<div data-figure="vakr itself">
		<dt>vakr itself</dt>
		<dd class="value"><Link href="/health">{trouble.length > 0 ? 'Trouble' : 'OK'}</Link></dd>
		<dd class="note" title={trouble.join(' ') || itself}>{itself}</dd>
	</div>
</StateStrip>
