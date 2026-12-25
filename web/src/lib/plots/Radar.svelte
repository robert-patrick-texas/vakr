<!--
@component
The radar: each device at its delay from the centre, by region around it (Appendix E.63 #14, #15,
#17; MPOS-008, WEB-T09).

The angle is only the place in the list: region, site, name. With two collectors a device has two
marks with a line between them, and never an average. The devices that moved, then those that give no answer, and then
the slowest have their names; the words of a mark name every other one.

Example: `<Radar rows={rows} who={['…']} {order} size={480} shadow="shadow" />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import type { DelayRow } from '#lib/api/types.ts';
	import { deviceHref } from '#lib/links.ts';
	import { fit } from './letters.ts';
	import Mark from './Mark.svelte';
	import { byPlace, markState, namedRows, placed, views } from './marks.ts';
	import Name from './Name.svelte';
	import { noteNames, plotName } from './plot-names.svelte.ts';
	import PlotFrame from './PlotFrame.svelte';
	import { delayScale, placeLabels, polar, type Label } from './scale.ts';
	import Shadow from './Shadow.svelte';

	interface Props {
		rows: DelayRow[];
		/** The collectors to draw. */
		who: string[];
		/** Every collector: its place gives its shape. */
		order: string[];
		size: number;
		shadow: 'shadow' | 'trail' | 'off';
	}

	const { rows, who, order, size, shadow }: Props = $props();
	noteNames(() => rows.map((r) => r.name));
	/** Names that a radar writes beside its marks (E.63). */
	const NAMES = 7;
	/** Room at both sides for the names of the regions, which stand outside the circle. */
	const SIDE = 84;
	/** Room for the name of a region beside the circle, up to the edge of the drawing. */
	const REGION = SIDE + 22;
	const width = $derived(size + 2 * SIDE);
	const centre = $derived(size / 2);
	const across = $derived(width / 2);
	const radius = $derived(size / 2 - 36);
	const list = $derived(byPlace(rows));
	const every = $derived(list.flatMap((r) => views(r, who).map((p) => placed(p) ?? 0)));
	const scale = $derived(delayScale(every));
	const angleOf = $derived((i: number) => (i / Math.max(1, list.length)) * 2 * Math.PI);
	const spots = $derived(
		list.map((row, i) => {
			const angle = angleOf(i);
			const marks = views(row, who).map((p) => {
				const delay = placed(p);
				const far = delay === null ? radius : scale.share(delay) * radius;
				const [x0, y] = polar(centre, far, angle);
				const x = x0 + SIDE;
				return { p, x, y, far, state: markState(p), collector: order.indexOf(p.collector_id) };
			});
			return { row, angle, marks };
		})
	);
	const regions = $derived.by(() => {
		const parts: { name: string; from: number; many: number }[] = [];
		list.forEach((row, i) => {
			const name = row.region?.split(' > ').at(-1) ?? 'No region';
			const last = parts.at(-1);
			if (last?.name === name) last.many += 1;
			else parts.push({ name, from: i, many: 1 });
		});
		return parts;
	});
	/** The names of the regions, each beside the circle at the middle of its part. */
	const places = $derived(
		(regions.length > 12 ? [] : regions).map((part): Label => {
			const angle = angleOf(part.from + (part.many - 1) / 2);
			const [x, y] = polar(centre, radius + 12, angle);
			const side = Math.sin(angle);
			return {
				key: String(part.from),
				x: x + SIDE,
				// Over the circle a name stands on its line, and under it the name hangs from it.
				y: y + 4 - Math.cos(angle) * 5,
				text: fit(part.name, REGION),
				anchor: side > 0.35 ? 'start' : side < -0.35 ? 'end' : 'middle'
			};
		})
	);
	const labels = $derived.by(() => {
		const texts = namedRows(list, who, NAMES).flatMap((row): Label[] => {
			const s = spots.find((one) => one.row === row);
			if (!s) return [];
			const m = s.marks.reduce((a, b) => (b.far > a.far ? b : a));
			const left = m.x > across;
			return [
				{
					key: row.device_id,
					x: m.x + (left ? -10 : 10),
					y: m.y + 4,
					text: plotName(row.name),
					whole: row.name,
					anchor: left ? 'end' : 'start',
					at: m.x
				}
			];
		});
		const marks = spots.flatMap((s) => s.marks.map((m): [number, number] => [m.x, m.y]));
		return placeLabels(texts, width, marks, places);
	});
</script>

<PlotFrame
	{width}
	height={size}
	label="Radar of the delay to {some(
		rows.length,
		'device'
	)}. The centre is the collector. Arrow keys go from device to device."
>
	{#each scale.lines.filter((l) => l !== 2) as ms (ms)}
		<circle class="gridline" cx={across} cy={centre} r={scale.share(ms) * radius} />
		<text x={across + 3} y={centre - scale.share(ms) * radius + 12}>{ms} ms</text>
	{/each}
	{#each regions.length > 1 ? regions : [] as part (part.from)}
		{const edge = $derived(polar(centre, radius, angleOf(part.from - 0.5)))}
		<line class="axis" x1={across} y1={centre} x2={edge[0] + SIDE} y2={edge[1]} />
	{/each}
	{#each places as l (l.key)}
		<text class="strong" data-region x={l.x} y={l.y} text-anchor={l.anchor}>{l.text}</text>
	{/each}
	{#each spots as s (s.row.device_id)}
		{#if s.marks.length > 1}
			<line
				class="axis"
				x1={s.marks[0]?.x}
				y1={s.marks[0]?.y}
				x2={s.marks.at(-1)?.x}
				y2={s.marks.at(-1)?.y}
			/>
		{/if}
		<g transform="translate({SIDE} 0)">
			{#each s.marks as m (m.p.collector_id)}
				<Shadow
					position={m.p}
					mode={shadow}
					{centre}
					{radius}
					angle={s.angle}
					{scale}
					collector={m.collector}
				/>
			{/each}
		</g>
	{/each}
	<circle class="centre" cx={across} cy={centre} r="3.5" />
	{#each spots as s (s.row.device_id)}
		{#each s.marks as m (m.p.collector_id)}
			<Mark row={s.row} {who} collector={m.collector} state={m.state} x={m.x} y={m.y} />
		{/each}
	{/each}
	{#each labels as l (l.key)}
		<Name href={deviceHref(l.key)} title={l.whole}>
			<text class="name" x={l.x} y={l.y} text-anchor={l.anchor}>{l.text}</text>
		</Name>
	{/each}
</PlotFrame>

<style>
	.centre {
		fill: var(--ink);
	}
</style>
