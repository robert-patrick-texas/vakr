<!--
@component
The network in one strip: devices by state, the age of the evidence, full circuits, and vakr itself
(12.2 items 1 and 6, UI-008; Appendix E.62 #7).

Every state that the API counts stands under its figure with its own count, so none is lost where two
share a figure. The figures open the device list with that filter, and the last one opens the Health
page. A collector in trouble is named under "vakr itself", never as a device that is down.

Example: `<StateFigures {overview} />`
-->
<script lang="ts">
	import { FULL_USE_PCT, HIGH_USE_PCT } from '#lib/format/units.ts';
	import { devicesHref } from '#lib/links.ts';
	import type { OverviewAnswer } from '#lib/query/reads.ts';
	import { stateFigures } from '#lib/sites/figures.ts';
	import { healthNotes } from '#lib/state/page-state.ts';
	import Link from './Link.svelte';

	interface Props {
		overview: OverviewAnswer;
	}

	const { overview }: Props = $props();
	const d = $derived(overview.devices);
	const figures = $derived(stateFigures(d.by_status));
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

<dl class="strip t-panel" aria-label="Device state" data-testid="state-figures">
	{#each figures as f (f.name)}
		<div data-figure={f.name}>
			<dt>{f.name}</dt>
			<dd class="value"><Link href={devicesHref({ bucket: [f.bucket] })}>{f.count}</Link></dd>
			<dd class="note" title={f.note}>{f.note}</dd>
		</div>
	{/each}
	<div data-figure="Evidence">
		<dt>Evidence</dt>
		<dd class="value"><Link href={devicesHref({ freshness: ['fresh'] })}>{d.fresh} fresh</Link></dd>
		<dd class="note">
			<Link href={devicesHref({ freshness: ['stale'] })}>{d.stale} stale</Link>,
			<Link href={devicesHref({ freshness: ['never'] })}>{d.never} never</Link>
		</dd>
	</div>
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
</dl>

<style>
	.strip {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(8.2em, 1fr));
		margin: 0.3rem 0 0.5rem;
		padding: 0.15rem 0;
	}
	.strip > div {
		padding: 0.1rem 0.7rem;
		min-width: 0;
		border-left: 1px solid var(--border);
	}
	.strip > div:first-child {
		border-left: 0;
	}
	dt,
	.note {
		color: var(--ink-secondary);
		font-size: 0.8em;
		line-height: 1.35;
	}
	dd {
		margin: 0;
	}
	.value {
		font-size: 1.15em;
		font-weight: 600;
		line-height: 1.35;
		font-variant-numeric: tabular-nums;
	}
	.note {
		overflow-wrap: anywhere;
	}
</style>
