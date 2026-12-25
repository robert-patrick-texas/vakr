<!--
@component
A site in trouble on the board of squares, as large as its trouble (UI-008; Appendix E.62 #4 to #6).

With up to 60 devices, each one is a square: large in trouble, small for the others. Their names come
from one read of the site's devices, made again only when the trouble there changes; until then, and
when it fails, the tile says how many others there are. With more than 60, a bar shows the whole site,
and a line for each kind in trouble has its devices, or their number. With `only` the tile stands for those
devices of the site alone, and reads no name.

The tile is one stop of the Tab key: the arrow keys go from the name to the squares.

Example: `<SiteTile {site} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { roving } from '#lib/a11y/roving.ts';
	import type { DeviceRef, SiteSummary } from '#lib/api/types.ts';
	import { deviceHref, devicesHref, siteHref } from '#lib/links.ts';
	import { siteNamesQuery } from '#lib/query/reads-sites.ts';
	import {
		attentionText,
		barParts,
		deviceSquares,
		inPlace,
		kindLines,
		shortAttention,
		sizeOf,
		troubleKey,
		type DeviceSquare,
		type KindLine,
		type Named
	} from '#lib/sites/board.ts';
	import { NO_KIND } from '#lib/sites/groups.ts';
	import { Held } from '#lib/sites/held.svelte.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import Square from './Square.svelte';

	interface Props {
		site: SiteSummary;
		/** A person is on the board: nothing moves. */
		still?: boolean;
		/** The devices of the site that a section of a custom page covers. */
		only?: DeviceRef[] | undefined;
	}

	const { site, still = false, only }: Props = $props();
	const wall = inKiosk();
	const large = $derived(sizeOf(site.devices) === 'many');
	const id = $derived(site.site_id);
	const names = createQuery(() => ({
		...siteNamesQuery(id ?? '', troubleKey(site)),
		enabled: !large && id !== null && !wall && !only
	}));
	const rows = $derived(only ? only.flatMap(named) : names.data?.rows);

	/**
	 * A device of a section, as a square needs it.
	 *
	 * @param d - The device.
	 * @returns It, once its state is known.
	 */
	function named(d: DeviceRef): Named[] {
		return d.status ? [{ device_id: d.device_id, name: d.name, status: d.status }] : [];
	}
	const squareId = (s: DeviceSquare) => s.id;
	const freshSquares = $derived(large ? [] : deviceSquares(site, rows));
	const squares = new Held<DeviceSquare[]>(
		{
			fresh: () => freshSquares,
			renewed: (held) => inPlace(held, freshSquares, squareId),
			same: () => true
		},
		() => still
	);
	const kindId = (line: KindLine) => line.kind.kind;
	const freshKinds = $derived(large ? kindLines(site) : []);
	const kinds = new Held<KindLine[]>(
		{
			fresh: () => freshKinds,
			// A kind whose trouble is over keeps its line, or the lines below would move up.
			renewed: (held) => [
				...held.map(
					(line) =>
						freshKinds.find((now) => kindId(now) === kindId(line)) ??
						({ ...line, squares: null, states: [] } satisfies KindLine)
				),
				...freshKinds.filter((now) => !held.some((line) => kindId(line) === kindId(now)))
			],
			same: () => true
		},
		() => still
	);
	const others = $derived(site.devices - squares.value.length);
	const href = $derived(id === null ? devicesHref({ bucket: ['attention'] }) : siteHref(id));
	const words = $derived(site.states.map((s) => `${s.count} ${s.label}`).join(', '));
</script>

<div
	class={['tile t-panel', { large }]}
	role="group"
	aria-label="{site.name}, {attentionText(site.states) ?? 'no trouble'}"
	data-site={site.name}
	data-fit
	{@attach roving()}
>
	<p class="name">
		{#if wall}{site.name}{:else}<a {href} data-stop title={site.region}>{site.name}</a>{/if}
		<span class="muted">{shortAttention(site.states)}</span>
	</p>
	{#if large}
		<div class="bar" role="img" aria-label={words} title={words}>
			{#each barParts(site.states) as part (part.state.label)}
				<span class={part.state.color} style:flex-grow={part.share}></span>
			{/each}
		</div>
		{#each kinds.value as line (line.kind.kind)}
			<div class="kind">
				<span>{line.kind.known ? line.kind.kind.replaceAll('-', ' ') : NO_KIND}</span>
				{#if line.squares}
					<span class="squares">
						{#each line.squares as s (s.id)}
							<Square href={deviceHref(s.id)} name={s.name} state={s.state} large />
						{/each}
					</span>
				{:else}
					<span class="counts">
						{#each line.states as s (s.label)}
							<b class={s.color} title={s.label}>
								<span aria-hidden="true">{s.icon}</span>
								{s.count}<span class="sr-only">{` ${s.label}`}</span>
							</b>
						{:else}<span class="muted">no trouble</span>{/each}
					</span>
				{/if}
				<span class="muted of">of {line.kind.devices}</span>
			</div>
		{/each}
	{:else}
		<div class="squares">
			{#each squares.value as s (s.id)}
				<Square href={deviceHref(s.id)} name={s.name} state={s.state} large={s.trouble} />
			{/each}
			{#if others > 0}<span class="muted rest">and {others} more</span>{/if}
		</div>
	{/if}
</div>

<style>
	.tile {
		padding: 0.3rem 0.6rem 0.4rem;
		min-width: 0;
	}
	.tile.large {
		grid-column: span 2;
	}
	p {
		margin: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	/* Inside the tile's edge, which would cut an outline around the link. */
	.name a:focus-visible {
		outline-offset: -2px;
	}
	.name .muted {
		margin-left: 0.4rem;
		font-size: 0.87rem;
	}
	.squares {
		display: flex;
		flex-wrap: wrap;
	}
	.rest {
		align-self: center;
		padding-left: 0.3rem;
		font-size: 0.8rem;
	}
	.bar {
		display: flex;
		gap: 2px;
		height: 10px;
		margin: 0.25rem 0;
	}
	.bar span {
		flex-basis: 0;
		min-width: 4px;
		border-radius: 2px;
		background: var(--edge-neutral);
	}
	.bar .red {
		background: var(--edge-error);
	}
	.bar .amber {
		background: var(--edge-attention);
	}
	.bar .green {
		background: color-mix(in srgb, var(--edge-good) 30%, var(--surface));
	}
	.kind {
		display: grid;
		grid-template-columns: 9.5rem 1fr max-content;
		gap: 0.5rem;
		align-items: center;
		min-height: 24px;
		font-size: 0.87rem;
	}
	.counts b {
		margin-right: 0.8rem;
	}
	.counts .red {
		color: var(--ink-error);
	}
	.counts .amber {
		color: var(--ink-attention);
	}
	/* The room of the board: two columns of tiles, or one. */
	@container (max-width: 37rem) {
		.tile.large {
			grid-column: auto;
		}
		.kind {
			grid-template-columns: 6rem 1fr max-content;
		}
	}
</style>
