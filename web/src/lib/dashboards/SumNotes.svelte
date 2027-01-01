<!--
@component
The lines above the graphs of a sum: which interfaces it lacks, when, and why (Appendix E.78; RATE-004, UI-010,
UI-014, UI-015).

One line names the interfaces without any reading in the window: they are not in the sum. Another says what the
hatch and the grey mean, and whose they are. The reason is the state of the port, and only the ports that have a
missing stretch are asked for it. The timeline holds 7 days, so a longer window says "not measured". The last
line says when a point is the average of several polls.

Example: `<SumNotes sums={graph.series} interfaces={[{ id: '…', name: 'ACME-7001' }]} collector={null} />`
-->
<script lang="ts">
	import { createQueries } from '@tanstack/svelte-query';
	import type { TimelineView } from '#lib/api/types.ts';
	import { isHere, lackWords, lackingOf, reasonsOf, slackOf } from '#lib/charts/lack-words.ts';
	import { stepText } from '#lib/charts/ping.ts';
	import { epoch } from '#lib/charts/series.ts';
	import { hatchedOf } from '#lib/charts/sum-words.ts';
	import type { SummedSeries } from '#lib/charts/sums.ts';
	import { keepEach } from '#lib/query/keep.ts';
	import { stateQuery } from '#lib/query/reads-sections.ts';
	import { frameOf } from './page-frame.ts';
	import { isLong } from './window.ts';

	interface Props {
		/** The sums under these lines. Without any, no interface was measured. */
		sums: SummedSeries[];
		/** Every interface that was asked for, in the order of the reader. */
		interfaces: { id: string; name: string }[];
		/** Those that have no capacity, where the use is drawn (`SummedUse`). */
		noCapacity?: string[];
		/** The one collector that somebody chose; null where each interface has the one that reads it. */
		collector: string | null;
	}

	const { sums, interfaces, noCapacity = [], collector }: Props = $props();
	const page = frameOf();
	const named = (ids: readonly string[]) =>
		interfaces
			.filter(({ id }) => ids.includes(id))
			.map(({ name }) => name)
			.join(', ');
	const never = $derived(
		sums.length > 0 ? sums.flatMap((s) => s.sum.never) : interfaces.map(({ id }) => id)
	);
	const lacking = $derived(lackingOf(sums.flatMap((s) => s.sum.lacks)));
	/** What the hatch means, and the grey: only where a graph has it. */
	const looks = $derived(
		[
			...(hatchedOf(sums).length > 0
				? ['Hatched: not all were measured, so the sum is at least this much.']
				: []),
			...(sums.some((s) => s.markers.length > 0) ? ['Grey: none was measured.'] : [])
		].join(' ')
	);
	/**
	 * The ports to ask for, as one text: the answer of another graph changes it only where it names another port.
	 * A new list of queries drops the requests that still run, and then asks for them again.
	 */
	const wanted = $derived(
		interfaces
			.filter(({ id }) => !isLong(page().window) && lacking.has(id))
			.map(({ id }) => id)
			.join()
	);
	const asked = $derived(wanted.split(',').filter(Boolean));
	const read = createQueries(() => ({
		queries: asked.map((id) => stateQuery(id, page().window, collector))
	}));
	const keep = keepEach<TimelineView>((t) => t.interface_id);
	/** A port keeps its last timeline until the new one is there: the reason stays in a refresh. */
	const states = $derived(
		keep(
			collector ?? '',
			asked,
			read.flatMap((q) => q.data ?? []),
			read.some((q) => q.isPending || q.isError)
		)
	);
	const whose = $derived.by(() => {
		const slack = Math.max(0, ...sums.map(slackOf));
		const { zone, preset, window } = page();
		const newest = Math.max(0, ...sums.map((s) => epoch(s.points.at(-1)?.t ?? window.start)));
		const clock = { zone, newest, end: epoch(window.end), live: preset !== null };
		return interfaces.flatMap(({ id, name }) => {
			const segments = states.find((t) => t.interface_id === id)?.segments ?? [];
			const reasons = lacking.get(id)?.flatMap((s) => reasonsOf(s, segments, slack));
			return reasons ? [lackWords(name, reasons, { ...clock, here: isHere(sums, id) })] : [];
		});
	});
	const averaged = $derived(sums.find((s) => s.sum.averaged !== null));
</script>

{#if never.length > 0}
	<p class="notice t-message t-attention" role="note">
		Not measured in this window, so not in the sum: {named(never)}.
	</p>
{/if}
{#if noCapacity.length > 0}
	<p class="muted">No capacity is known, so not in the use: {named(noCapacity)}.</p>
{/if}
{#if whose.length > 0}
	<p class="muted" data-testid="whose-gaps">{looks} {whose.join('; ')}.</p>
{/if}
{#if averaged}
	<p class="muted">Each point is the average of a step of {stepText(averaged)}.</p>
{/if}

<style>
	p.muted {
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
</style>
