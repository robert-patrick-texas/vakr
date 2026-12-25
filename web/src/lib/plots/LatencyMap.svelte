<!--
@component
The latency map: the collector in the centre, and each site at its delay (Appendix E.63 #14, #15,
#17; MPOS-008, WEB-T09).

Distance is latency, and it needs no coordinates. The angle is the place of the site by region and
name, so two maps of the same devices have a site at the same angle. A site with several marks has a
line through them. With `alone`, the map shows the devices of one site, each with its own name.

Example: `<LatencyMap rows={rows} collector="…" place={0} size={520} shadow="shadow" />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import type { DelayRow } from '#lib/api/types.ts';
	import { deviceHref, siteHref } from '#lib/links.ts';
	import { atPlaces, NO_SITE } from './labels.ts';
	import Mark from './Mark.svelte';
	import { markState, placed, views } from './marks.ts';
	import Name from './Name.svelte';
	import { noteNames, plotName } from './plot-names.svelte.ts';
	import PlotFrame from './PlotFrame.svelte';
	import { delayScale, placeLabels, pointsText, polar, type Label } from './scale.ts';
	import Shadow from './Shadow.svelte';

	interface Props {
		rows: DelayRow[];
		/** The one collector that this map is drawn from. */
		collector: string;
		/** Its place among all collectors, which gives its shape. */
		place: number;
		/** Its name. */
		from: string;
		size: number;
		shadow: 'shadow' | 'trail' | 'off';
		/** One site alone: its devices go all the way round. */
		alone?: boolean;
		/** Devices in trouble and all devices of a site, by its ID. */
		trouble?: ReadonlyMap<string, readonly [number, number]>;
	}

	const {
		rows,
		collector,
		place,
		from,
		size,
		shadow,
		alone = false,
		trouble = new Map()
	}: Props = $props();
	noteNames(() => rows.map((r) => r.name));
	/**
	 * Say in words how many devices of a site need attention.
	 *
	 * @param name - The name on the map, such as `Houston 3/47`.
	 * @returns Such as `Houston, 3 of 47 need attention`.
	 */
	const inWords = (name: string) => name.replace(/ (\d+)\/(\d+)$/, ', $1 of $2 need attention');
	const centre = $derived(size / 2);
	const radius = $derived(size / 2 - 34);
	const who = $derived([collector]);
	/** Each site with its devices; one site alone gives each device a place of its own. */
	const groups = $derived(atPlaces(rows, alone));
	const scale = $derived(delayScale(rows.flatMap((r) => views(r, who).map((p) => placed(p) ?? 0))));
	const sites = $derived(
		groups.map(([key, devices], i) => {
			const turn = (2 * Math.PI) / groups.length;
			const marks = devices.flatMap((row, j) => {
				const [p] = views(row, who);
				if (!p) return [];
				// The devices of a site stand beside each other, inside the site's own angle.
				const beside = devices.length > 1 ? ((j + 0.5) / devices.length - 0.5) * turn * 0.72 : 0;
				const angle = i * turn + beside;
				const delay = placed(p);
				const [x, y] = polar(centre, delay === null ? radius : scale.share(delay) * radius, angle);
				return [{ row, p, angle, x, y, state: markState(p) }];
			});
			const [first] = devices;
			const [bad = 0, all = 0] = trouble.get(key) ?? [];
			const site = alone ? (first?.name ?? '') : (first?.site ?? 'No site');
			return { key, marks, hot: marks.some((m) => m.p.stands_out) || bad > 0,
				name: bad > 0 && !alone ? `${site} ${bad}/${all}` : site };
		}) // prettier-ignore
	);
	const labels = $derived.by(() => {
		const texts = sites.flatMap((s): (Label & { hot: boolean })[] => {
			// The name stands at the mark that a person looks for.
			const m = s.marks.find((one) => one.p.stands_out) ?? s.marks[0];
			if (!m) return [];
			const right = m.x > centre;
			return [{ key: s.key, x: m.x + (right ? 10 : -10), y: m.y + 4, text: alone ? plotName(s.name) : s.name, whole: s.name, hot: s.hot, quiet: !s.hot,
				anchor: right ? 'start' : 'end', at: m.x }]; // prettier-ignore
		});
		// What stands out has the first call on the room.
		texts.sort((a, b) => Number(b.hot) - Number(a.hot));
		const hot = new Set(texts.filter((t) => t.hot).map((t) => t.key));
		const marks = sites.flatMap((s) => s.marks.map((m): [number, number] => [m.x, m.y]));
		return placeLabels(texts, size, marks).map((l) => ({ ...l, hot: hot.has(l.key) }));
	});
</script>

<PlotFrame
	width={size}
	height={size}
	label="Latency map from {from}: {alone
		? `${some(sites.length, 'device')} of one site`
		: `${some(rows.length, 'device')} at ${some(sites.filter((s) => s.key !== NO_SITE).length, 'site')}`}. Distance is delay. Arrow keys go from mark to mark."
>
	{#each scale.lines as ms (ms)}
		<circle class="gridline" cx={centre} cy={centre} r={scale.share(ms) * radius} />
		{#if ms !== 2}
			<!-- The first circle has no room for its number: the names of the nearest sites stand there. -->
			<text x={centre + 3} y={centre - scale.share(ms) * radius + 12}>{ms} ms</text>
		{/if}
	{/each}
	{#each sites as s (s.key)}
		{#if s.marks.length > 1}
			<polyline class="axis" points={pointsText(s.marks.map((m) => [m.x, m.y] as const))} />
		{/if}
		{#each s.marks as m (m.row.device_id)}
			<Shadow
				position={m.p}
				mode={shadow}
				{centre}
				{radius}
				angle={m.angle}
				{scale}
				collector={place}
			/>
		{/each}
	{/each}
	<circle class="centre" cx={centre} cy={centre} r="6" />
	{#each sites as s (s.key)}
		{#each s.marks as m (m.row.device_id)}
			<Mark row={m.row} {who} collector={place} state={m.state} x={m.x} y={m.y} />
		{/each}
	{/each}
	{#each labels as l (l.key)}
		{const site = $derived(!alone && l.key !== NO_SITE)}
		{const words = $derived(l.hot ? 'name' : 'quiet')}
		{#snippet text()}
			<text class={words} x={l.x} y={l.y} text-anchor={l.anchor}>{l.text}</text>
		{/snippet}
		{#if site || alone}
			<Name
				href={site ? siteHref(l.key) : deviceHref(l.key)}
				site={site ? inWords(l.text) : undefined}
				title={site ? undefined : l.whole}
			>
				{@render text()}
			</Name>
		{:else}{@render text()}{/if}
	{/each}
</PlotFrame>

<style>
	.centre {
		fill: var(--ink);
	}
</style>
