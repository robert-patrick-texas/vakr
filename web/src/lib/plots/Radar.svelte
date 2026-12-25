<!--
@component
The radar: each device at its delay from the centre, by region around it (Appendix E.63 #14, #15,
#17; MPOS-008, WEB-T09).

The angle is only the place in the list: region, site, name. With two collectors a device has two
marks with a line between them, and never an average. The devices that stand out the most, and then the slowest, have their
names; the words of a mark name every other one.

Example: `<Radar rows={rows} who={['…']} {order} size={480} shadow="shadow" />`
-->
<script lang="ts">
	import type { DelayRow } from '#lib/api/types.ts';
	import Mark from './Mark.svelte';
	import { byPlace, markState, oddness, placed, views } from './marks.ts';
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
	/** Names that a radar writes beside its marks (E.63). */
	const NAMES = 7;
	const centre = $derived(size / 2);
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
				const [x, y] = polar(centre, far, angle);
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
	const labels = $derived.by(() => {
		const far = (s: (typeof spots)[number]) => Math.max(0, ...s.marks.map((m) => m.far));
		const first = [...spots]
			.filter((s) => s.marks.length > 0)
			.sort((a, b) => oddness(b.row, who) - oddness(a.row, who) || far(b) - far(a))
			.slice(0, NAMES);
		const texts = first.map((s): Label => {
			const m = s.marks.reduce((a, b) => (b.far > a.far ? b : a));
			const left = m.x > centre;
			return {
				key: s.row.device_id,
				x: m.x + (left ? -10 : 10),
				y: m.y + 4,
				text: s.row.name,
				anchor: left ? 'end' : 'start',
				at: m.x
			};
		});
		const marks = spots.flatMap((s) => s.marks.map((m): [number, number] => [m.x, m.y]));
		return placeLabels(texts, size, marks);
	});
</script>

<PlotFrame
	width={size}
	height={size}
	label="Radar of the delay to {rows.length} devices. The centre is the collector. Arrow keys go from device to device."
>
	{#each scale.lines.filter((l) => l !== 2) as ms (ms)}
		<circle class="gridline" cx={centre} cy={centre} r={scale.share(ms) * radius} />
		<text x={centre + 3} y={centre - scale.share(ms) * radius + 12}>{ms} ms</text>
	{/each}
	{#each regions as part (part.from)}
		{const edge = $derived(polar(centre, radius, angleOf(part.from - 0.5)))}
		{const middle = $derived(polar(centre, radius + 16, angleOf(part.from + (part.many - 1) / 2)))}
		{#if regions.length > 1}
			<line class="axis" x1={centre} y1={centre} x2={edge[0]} y2={edge[1]} />
		{/if}
		{#if regions.length <= 12}
			<text class="strong" x={middle[0]} y={middle[1] + 4} text-anchor="middle">{part.name}</text>
		{/if}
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
	{/each}
	<circle class="centre" cx={centre} cy={centre} r="3.5" />
	{#each spots as s (s.row.device_id)}
		{#each s.marks as m (m.p.collector_id)}
			<Mark row={s.row} {who} collector={m.collector} state={m.state} x={m.x} y={m.y} />
		{/each}
	{/each}
	{#each labels as l (l.key)}
		<text class="name" x={l.x} y={l.y} text-anchor={l.anchor}>{l.text}</text>
	{/each}
</PlotFrame>

<style>
	.centre {
		fill: var(--ink);
	}
</style>
