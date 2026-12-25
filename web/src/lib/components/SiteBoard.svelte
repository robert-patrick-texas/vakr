<!--
@component
Every site as squares, each as large as its trouble (UI-008, UI-009, UI-011; Appendix E.62 #4 to #6).

The sites in trouble have a tile, the worst first, 12 at a time. A site with no trouble is one square, in
a row with the sites of its size. The line above the board says the name and the state of the square
under the pointer or the keyboard. One read draws it all: `GET /site-summaries`. No tile and no square moves
while a person is on the board; each one shows its new state where it stands.

A custom page gives the sites of the devices that it covers, and the names of those devices. Where they are at
12 sites or fewer, each site has a tile, so a reader sees every device that was chosen (E.63 #31).

Example: `<SiteBoard view={answer} />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import { roving } from '#lib/a11y/roving.ts';
	import type { DeviceRef, SiteBoardView } from '#lib/api/types.ts';
	import { devicesHref, siteHref } from '#lib/links.ts';
	import {
		SIZE_WORDS,
		TILES,
		calmMark,
		devicesText,
		hurtText,
		renewedBoard,
		sameBoard,
		siteBoard,
		type Board
	} from '#lib/sites/board.ts';
	import { Held, Presence } from '#lib/sites/held.svelte.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import OrderHeld from './OrderHeld.svelte';
	import SiteTile from './SiteTile.svelte';
	import Square from './Square.svelte';

	interface Props {
		view: Pick<SiteBoardView, 'sites' | 'devices'>;
		/** The devices that the board covers, where it does not cover every one. */
		only?: DeviceRef[];
	}

	const { view, only }: Props = $props();
	const wall = inKiosk();
	const there = new Presence();
	/** On a wall nobody is there, wherever the pointer lies. */
	const inside = () => !wall && there.inside;
	const fresh = $derived(siteBoard(view.sites, only !== undefined && view.sites.length <= TILES));
	const names = $derived(only && Map.groupBy(only, (d) => d.site_id));
	const list = new Held<Board>(
		{
			fresh: () => fresh,
			renewed: (held) => renewedBoard(held, view.sites),
			same: sameBoard
		},
		inside
	);
	const board = $derived(list.value);
	const places = $derived(view.sites.filter((s) => s.site_id !== null).length);
	const calm = $derived(
		fresh.calm.flatMap(([, some]) => some).filter((s) => s.site_id !== null).length
	);
	let most = $state(TILES);
	let says = $state('');

	/**
	 * Say the square under the pointer or the keyboard.
	 *
	 * @param event - Where the pointer or the keyboard went.
	 */
	function tell(event: Event): void {
		const square = (event.target as Element).closest<HTMLElement>('[data-says]');
		says = square?.dataset['says'] ?? '';
	}

	/**
	 * Follow the pointer and the keyboard over the board.
	 *
	 * @param node - The board.
	 * @returns A function that stops it.
	 */
	function follow(node: HTMLElement): () => void {
		const clear = () => (says = '');
		const on = [
			['pointerover', tell],
			['focusin', tell],
			['pointerleave', clear]
		] as const;
		for (const [name, run] of on) node.addEventListener(name, run);
		return () => {
			for (const [name, run] of on) node.removeEventListener(name, run);
		};
	}
</script>

<div class="board t-panel" data-testid="site-board" {@attach follow} {@attach there.watch}>
	<p class="line">
		<span>
			{view.devices.toLocaleString('en')}
			{view.devices === 1 ? 'device' : 'devices'} at {places}
			{places === 1 ? 'site' : 'sites'}. {hurtText(view.sites.filter((s) => s.trouble_total > 0))}
		</span>
		<!-- The square itself is heard; this is for the eye. -->
		<b class="says" aria-hidden="true" data-testid="board-says">{says}</b>
	</p>
	{#if board.hurt.length > 0}
		<div class="tiles">
			{#each board.hurt.slice(0, most) as site (site.site_id ?? '')}<SiteTile
					{site}
					only={names && (names.get(site.site_id) ?? [])}
					still={inside()}
				/>{/each}
		</div>
		{#if board.hurt.length > most}
			{#if wall}
				<p class="muted">And {some(board.hurt.length - most, 'more site')} with trouble.</p>
			{:else}
				<button type="button" onclick={() => (most += TILES)}>
					Show {Math.min(TILES, board.hurt.length - most)} more of {some(
						board.hurt.length - most,
						'site'
					)}
				</button>
			{/if}
		{/if}
	{/if}
	{#if board.calm.length > 0}
		<!-- A wall without room for these rows still has the count of sites in its first line. -->
		<div data-fit="quiet">
			<h3>
				{calm}
				{calm === 1 ? 'site' : 'sites'} with no trouble, one square for each site
			</h3>
			{#each board.calm as [size, some] (size)}
				<div class="calm" role="group" aria-label={SIZE_WORDS[size]} {@attach roving()}>
					<span class="muted">{SIZE_WORDS[size]}</span>
					<span class="squares">
						{#each some as site (site.site_id ?? '')}
							<Square
								href={site.site_id === null ? devicesHref({}) : siteHref(site.site_id)}
								name={site.site_id === null ? 'Devices without a site' : site.name}
								state={calmMark(site)}
								note={site.devices > 0 ? devicesText(site.devices) : undefined}
							/>
						{/each}
					</span>
				</div>
			{/each}
		</div>
	{/if}
	{#if !wall}<OrderHeld {list} />{/if}
</div>

<style>
	.board {
		container-type: inline-size;
		padding: 0.4rem 0.7rem 0.5rem;
	}
	.line {
		display: flex;
		justify-content: space-between;
		gap: 1rem;
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
	/* One line whatever its length: the board under it never moves. */
	.says {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.tiles {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(min(18rem, 100%), 1fr));
		grid-auto-flow: dense;
		gap: 0.45rem;
	}
	.tiles + button {
		margin-top: 0.45rem;
	}
	h3 {
		margin: 0.5rem 0 0.1rem;
		font-size: 0.93rem;
	}
	.calm {
		display: grid;
		grid-template-columns: 11rem 1fr;
		align-items: start;
		font-size: 0.87rem;
		line-height: 24px;
	}
	.squares {
		display: flex;
		flex-wrap: wrap;
	}
	@media (max-width: 40rem) {
		.calm {
			grid-template-columns: 1fr;
		}
	}
</style>
