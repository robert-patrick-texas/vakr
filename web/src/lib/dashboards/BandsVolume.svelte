<!--
@component
The volume of the circuits of a stack in the page's window, and of all of them (Appendix E.60 #13,
E.63 #24; RATE-004).

The octets are the counters' own. A direction that was not measured is "—", never 0. The sum
has the words "at least" while any part of the window was not measured, because it lacks that part. The last column says how much time was not
measured.

Example: `<BandsVolume circuits={[{ id: '…', name: 'Example ISP' }]} collector={null} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { VolumeView } from '#lib/api/types.ts';
	import Link from '#lib/components/Link.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { percent } from '#lib/format/units.ts';
	import { byteSize, unmeasured } from '#lib/format/volume.ts';
	import { interfaceHref } from '#lib/links.ts';
	import { volumesQuery } from '#lib/query/reads-sections.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';

	interface Props {
		/** `whole` is the name with nothing left out, for the title and a screen reader (E.62 #14). */
		circuits: { id: string; name: string; whole: string }[];
		collector: string | null;
	}

	const { circuits, collector }: Props = $props();
	const page = frameOf();
	const query = createQuery(() =>
		volumesQuery(
			circuits.map((c) => c.id),
			page().window,
			collector
		)
	);
	const shown = $derived(
		pageState(query, { partial: (d) => (d.available ? [] : [d.reason ?? 'not available']) })
	);
	const plus = (a: number | null, b: number | null) =>
		a === null || b === null ? (a ?? b) : a + b;

	/**
	 * The volume of each circuit.
	 *
	 * @param views - The answer's circuits.
	 * @returns A line for each circuit.
	 */
	function lines(views: readonly VolumeView[]) {
		return circuits.map(({ id, name, whole }) => {
			const p = views.find((v) => v.interface_id === id)?.positions[0];
			const [into, out] = [p?.inbound.octets ?? null, p?.outbound.octets ?? null];
			const missing = Math.max(
				p?.inbound.unmeasured_minutes ?? 0,
				p?.outbound.unmeasured_minutes ?? 0
			);
			return { id, name, title: whole, into, out, both: into === null || out === null ? null : into + out, whole: into !== null && out !== null,
				missing: p ? unmeasured(missing) : 'all of it' }; // prettier-ignore
		});
	}

	/**
	 * All circuits together.
	 *
	 * @param each - The lines.
	 * @returns The sums, and whether each circuit is in them.
	 */
	function sums(each: ReturnType<typeof lines>) {
		const of = (key: 'into' | 'out' | 'both') =>
			each.reduce<number | null>((sum, l) => plus(sum, l[key]), null);
		return {
			into: of('into'),
			out: of('out'),
			both: of('both'),
			// A minute that was not measured is missing from the sum as well.
			whole: each.every((l) => l.whole && l.missing === '')
		};
	}
</script>

<PageStatus state={shown} label="Volume">
	{#snippet children(answer)}
		{const each = $derived(lines(answer.interfaces))}
		{const all = $derived(sums(each))}
		<div class="table-wrap">
			<table class="density-compact" data-testid="volume">
				<caption>Volume{page().preset ? ` in ${page().preset}` : ' in this window'}</caption>
				<thead>
					<tr>
						<th scope="col">Circuit</th>
						<th scope="col" class="num">Inbound</th>
						<th scope="col" class="num">Outbound</th>
						<th scope="col" class="num">Together</th>
						<th scope="col" class="num">Share</th>
						<th scope="col" class="num">Not measured</th>
					</tr>
				</thead>
				<tbody>
					{#each each as l (l.id)}
						<tr>
							<th scope="row">
								<Link href={interfaceHref(l.id)}>
									{#if l.title === l.name}{l.name}{:else}
										<span aria-hidden="true" title={l.title}>{l.name}</span>
										<span class="sr-only">{l.title}</span>
									{/if}
								</Link>
							</th>
							<td class="num">{byteSize(l.into)}</td>
							<td class="num">{byteSize(l.out)}</td>
							<td class="num">{byteSize(l.both)}</td>
							<td class="num">
								{l.both === null || !all.both ? '—' : percent((l.both / all.both) * 100)}
							</td>
							<td class="num">{l.missing || 'nothing'}</td>
						</tr>
					{/each}
				</tbody>
				{#if circuits.length > 1}
					<tfoot>
						<tr>
							<th scope="row">All {circuits.length}{all.whole ? '' : ', at least'}</th>
							<td class="num">{byteSize(all.into)}</td>
							<td class="num">{byteSize(all.out)}</td>
							<td class="num">{byteSize(all.both)}</td>
							<td class="num">{all.both ? '100%' : '—'}</td>
							<td></td>
						</tr>
					</tfoot>
				{/if}
			</table>
		</div>
	{/snippet}
</PageStatus>

<style>
	table {
		width: auto;
	}
	th[scope='row'] {
		font-weight: 400;
	}
	tfoot th,
	tfoot td {
		font-weight: 600;
	}
</style>
