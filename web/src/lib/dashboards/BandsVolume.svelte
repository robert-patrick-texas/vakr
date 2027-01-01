<!--
@component
The volume of the circuits of a stack, or of the interfaces of a sum, in the page's window, and of all of
them (Appendix E.60 #13, E.63 #24, E.80 #4; RATE-004).

The octets are the counters' own. A direction that was not measured is "—", never 0. The sum
has the words "at least" while any part of the window was not measured, because it lacks that part. The last column says how much time was not
measured.

With `onTick` each row has a tick, and the sum has the ticked ones alone. The rows are then there before
the volume is, and also where it cannot be counted: a window of more than 90 days. The caption then says that
the volume loads: a notice over the table would move it, and all that stands under it.

Example: `<BandsVolume circuits={[{ id: '…', name: 'Example ISP' }]} collector={null} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { VolumeView } from '#lib/api/types.ts';
	import Link from '#lib/components/Link.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { percent } from '#lib/format/units.ts';
	import { byteSize, oneAfterAnother, unmeasured } from '#lib/format/volume.ts';
	import { interfaceHref } from '#lib/links.ts';
	import { volumesQuery } from '#lib/query/reads-sections.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';
	import { isCounted } from './window.ts';

	interface Props {
		/** `whole` is the name with nothing left out, for the title and a screen reader (E.62 #14). */
		circuits: { id: string; name: string; whole: string }[];
		collector: string | null;
		/** Heads the column of the names. */
		noun?: string;
		/** Those whose tick is off: they do not count in the sum. */
		off?: readonly string[];
		/** Hears a tick that a person takes off or sets. */
		onTick?: ((id: string, on: boolean) => void) | undefined;
	}

	const { circuits, collector, noun = 'Circuit', off = [], onTick }: Props = $props();
	const page = frameOf();
	const counted = $derived(isCounted(page().window));
	const query = createQuery(() => ({
		...volumesQuery(
			circuits.map((c) => c.id),
			page(),
			collector
		),
		enabled: counted
	}));
	const shown = $derived(
		pageState(query, { partial: (d) => (d.available ? [] : [d.reason ?? 'not available']) })
	);
	const loading = $derived(counted && shown.kind === 'loading');
	const plus = (a: number | null, b: number | null) =>
		a === null || b === null ? (a ?? b) : a + b;

	/**
	 * The volume of each circuit.
	 *
	 * @param views - The answer's circuits; null while there is none.
	 * @returns A line for each circuit.
	 */
	function lines(views: readonly VolumeView[] | null) {
		return circuits.map(({ id, name, whole }) => {
			const parts = oneAfterAnother(views?.find((v) => v.interface_id === id)?.positions ?? []);
			const sumOf = (side: 'inbound' | 'outbound') =>
				parts.reduce<number | null>((n, p) => plus(n, p[side].octets), null);
			const [into, out] = [sumOf('inbound'), sumOf('outbound')];
			const missing = parts.reduce(
				(n, p) => n + Math.max(p.inbound.unmeasured_minutes, p.outbound.unmeasured_minutes),
				0
			);
			return { id, name, title: whole, into, out, both: into === null || out === null ? null : into + out, whole: into !== null && out !== null,
				missing: parts.length > 0 ? unmeasured(missing) : views ? 'all of it' : '—' }; // prettier-ignore
		});
	}

	/**
	 * All circuits together, without those whose tick is off.
	 *
	 * @param each - The lines.
	 * @returns The sums, how many circuits they have, and whether each of these was measured whole.
	 */
	function sums(each: ReturnType<typeof lines>) {
		const inSum = each.filter((l) => !off.includes(l.id));
		const of = (key: 'into' | 'out' | 'both') =>
			inSum.reduce<number | null>((sum, l) => plus(sum, l[key]), null);
		return {
			many: inSum.length,
			into: of('into'),
			out: of('out'),
			both: of('both'),
			// A minute that was not measured is missing from the sum as well.
			whole: inSum.every((l) => l.whole && l.missing === '')
		};
	}
</script>

{#snippet table(views: readonly VolumeView[] | null)}
	{const each = $derived(lines(views))}
	{const all = $derived(sums(each))}
	<div class="table-wrap">
		<table class="density-compact" data-testid="volume">
			<caption>
				Volume{page().preset ? ` in ${page().preset}` : ' in this window'}{#if loading}<span
						class="muted"
						data-state="loading"
					>
						, loading…
					</span>{/if}
			</caption>
			<thead>
				<tr>
					{#if onTick}<th scope="col">Sum</th>{/if}
					<th scope="col">{noun}</th>
					<th scope="col" class="num">Inbound</th>
					<th scope="col" class="num">Outbound</th>
					<th scope="col" class="num">Together</th>
					<th scope="col" class="num">Share</th>
					<th scope="col" class="num">Not measured</th>
				</tr>
			</thead>
			<tbody>
				{#each each as l (l.id)}
					{const out = $derived(off.includes(l.id))}
					<tr class={{ out }}>
						{#if onTick}
							<td>
								<input
									type="checkbox"
									aria-label="{l.title} in the sum"
									checked={!out}
									onchange={(e) => onTick(l.id, e.currentTarget.checked)}
								/>
							</td>
						{/if}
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
							{out || l.both === null || !all.both ? '—' : percent((l.both / all.both) * 100)}
						</td>
						<td class="num">{l.missing || 'nothing'}</td>
					</tr>
				{/each}
			</tbody>
			{#if circuits.length > 1}
				<tfoot>
					<tr>
						{#if onTick}<td></td>{/if}
						<th scope="row">
							{all.many < circuits.length
								? `${all.many} of ${circuits.length}`
								: `All ${all.many}`}{all.whole || (all.into === null && all.out === null)
								? ''
								: ', at least'}
						</th>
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

{#if !counted}
	<p class="muted">The volume is counted for at most 90 days.</p>
{:else if !onTick || !loading}
	<PageStatus state={shown} label="Volume">
		{#snippet children(answer)}
			{#if !onTick}{@render table(answer.interfaces)}{/if}
		{/snippet}
	</PageStatus>
{/if}
<!-- One table from the first moment, so a tick keeps the keyboard when the volume comes. -->
{#if onTick}{@render table((counted && query.data?.interfaces) || null)}{/if}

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
	.out :is(td, th) {
		color: var(--ink-muted);
	}
</style>
