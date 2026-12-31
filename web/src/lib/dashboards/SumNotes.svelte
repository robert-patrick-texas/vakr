<!--
@component
The lines above the graphs of a sum: which interfaces it lacks, when, and why (Appendix E.78; RATE-004, UI-010,
UI-014, UI-015).

One line names the interfaces without any reading in the window: they are not in the sum. Another says what the
hatch and the grey mean, and whose they are. The reason is the state of the port, and only the ports that have a
missing stretch are asked for it. The timeline holds 7 days, so a longer window says "not measured". The last
line says when a point is the average of several polls.

Example: `<SumNotes sums={graph.series} interfaces={[{ id: '…', name: 'ACME-7001' }]} />`
-->
<script lang="ts">
	import { createQueries } from '@tanstack/svelte-query';
	import { lackWords, lackingOf, reasonsOf, slackOf } from '#lib/charts/lack-words.ts';
	import type { SummedSeries } from '#lib/charts/sums.ts';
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
	}

	const { sums, interfaces, noCapacity = [] }: Props = $props();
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
	const looks = $derived.by(() => {
		const all = (s: SummedSeries) => s.sum.of - s.sum.never.length;
		const some = sums.some((s) => s.sum.lacks.some((l) => l.ids.length < all(s)));
		const none = sums.some((s) => s.sum.lacks.some((l) => l.ids.length === all(s)));
		return [
			...(some ? ['Hatched: not all were measured, so the sum is at least this much.'] : []),
			...(none ? ['Grey: none was measured.'] : [])
		].join(' ');
	});
	const collector = $derived(sums[0]?.collector_id ?? null);
	const asked = $derived(isLong(page().window) ? [] : [...lacking.keys()]);
	const states = createQueries(() => ({
		queries: asked.map((id) => stateQuery(id, page().window, collector))
	}));
	const whose = $derived.by(() => {
		const slack = Math.max(0, ...sums.map(slackOf));
		const { zone, preset, window } = page();
		const clock = { zone, slack, end: Date.parse(window.end) / 1000, live: preset !== null };
		return interfaces.flatMap(({ id, name }) => {
			const segments = states[asked.indexOf(id)]?.data?.segments ?? [];
			const reasons = lacking.get(id)?.flatMap((s) => reasonsOf(s, segments, slack));
			return reasons ? [lackWords(name, reasons, clock)] : [];
		});
	});
	const step = $derived(Math.max(0, ...sums.map((s) => s.sum.averaged ?? 0)));
	const long = $derived(step >= 3600 ? `${step / 3600} h` : `${step / 60} min`);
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
{#if step > 0}
	<p class="muted" data-testid="averaged">Each point is the average of a step of {long}.</p>
{/if}

<style>
	p.muted {
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
</style>
