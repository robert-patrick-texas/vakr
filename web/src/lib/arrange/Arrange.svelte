<!--
@component
A list that a person arranges by hand: drag, Up and Down, "Move to place", and the keys (UI-005, UI-011,
LIFE-007, DB-003; Appendix E.62 #15 to #17).

Each move is saved at once in one request, all or nothing, with **Undo**. On the handle, Space or Enter
lifts the row, the arrow keys move it, Space or Enter puts it down, and Escape puts it back; each step is
said aloud. A row that is held at the edge of the window scrolls the page. **Clear our order** takes every
number away, with Undo. A row moves only inside its band. When the save is refused the row goes back, and the reason
stands above the list with the names of the rows that somebody else changed. `Arranger` holds all that.

Example: `<Arrange caption="Devices of Depot" {rows} most={600} save={send} />`
-->
<script lang="ts">
	import { tick, type Snippet } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { Arranger } from './arranger.svelte.ts';
	import type { ArrangeRow, OrderSave } from './parts.ts';

	/** Rows shown at first, and how many more each press adds (E.62). */
	const ROWS = 40;

	interface Props {
		caption: string;
		/** Every row in our order, band by band. */
		rows: ArrangeRow[];
		/** The most rows that one request may name. */
		most: number;
		save: (change: OrderSave) => Promise<void>;
		/** Stands at the end of a row, such as the star of a key device. */
		mark?: Snippet<[ArrangeRow]>;
	}

	const { caption, rows, most, save, mark }: Props = $props();
	let find = $state('');
	let shown = $state(ROWS);
	let placing = $state<string | null>(null);
	let body: HTMLTableSectionElement;
	const order = new Arranger({
		rows: () => rows,
		most: () => most,
		save: () => save,
		focus: focusRow,
		boxes: () =>
			[...body.querySelectorAll<HTMLElement>('tr[data-row]')].map((row) => {
				const { top, bottom } = row.getBoundingClientRect();
				return { id: row.dataset['row'] ?? '', top, bottom };
			}),
		more: () => void (matching.length > shown && (shown += ROWS))
	});
	const text = $derived(find.trim().toLowerCase());
	const matching = $derived(
		text
			? order.list.filter((r) => `${r.name} ${r.about}`.toLowerCase().includes(text))
			: order.list
	);

	/**
	 * Put the keyboard back on a control of a row, which moved with its row.
	 *
	 * @param id - The row.
	 * @param control - The control; the handle when that one is off now.
	 */
	async function focusRow(id: string, control: string): Promise<void> {
		await tick();
		const row = body.querySelector(`tr[data-row="${CSS.escape(id)}"]`);
		const wanted = row?.querySelector<HTMLButtonElement>(`[data-do="${control}"]`);
		const handle = row?.querySelector<HTMLElement>('[data-do="handle"]');
		(wanted && !wanted.disabled ? wanted : handle)?.focus();
	}

	/**
	 * Take the place that a person typed.
	 *
	 * @param event - The key.
	 * @param row - The row.
	 */
	function typed(
		event: KeyboardEvent & { currentTarget: HTMLInputElement },
		row: ArrangeRow
	): void {
		if (event.key !== 'Enter' && event.key !== 'Escape') return;
		event.preventDefault();
		const to = Math.round(Number(event.currentTarget.value));
		const count = order.bandOf(row).length;
		if (event.key === 'Enter' && !(to >= 1 && to <= count)) {
			announce(`Type a place from 1 to ${count}.`);
			return;
		}
		placing = null;
		if (event.key === 'Enter') void order.moveTo(row, to - 1, 'place');
		else void focusRow(row.id, 'place');
	}
</script>

{#snippet control(row: ArrangeRow, what: string, sign: string, off: boolean, run: () => void)}
	{const name = $derived({ up: 'Up', down: 'Down' }[what] ?? 'Move to place')}
	<button
		type="button"
		data-do={what}
		disabled={off}
		aria-label="{name}: {row.name}"
		title={name}
		onclick={run}
	>
		<span aria-hidden="true">{sign}</span>
	</button>
{/snippet}

{#snippet controls(row: ArrangeRow, place: number, count: number)}
	<button
		type="button"
		class="handle"
		data-do="handle"
		title="Drag to move"
		aria-label="Handle of {row.name}, place {place + 1} of {count}"
		aria-pressed={order.lifted === row.id}
		disabled={count < 2}
		onpointerdown={(e) => order.drag(e, row)}
		onkeydown={(e) => order.keys(e, row)}
	>
		<span aria-hidden="true">⠿</span>
	</button>
	{@render control(row, 'up', '▲', order.busy || place === 0, () => {
		void order.moveTo(row, place - 1, 'up');
	})}
	{@render control(row, 'down', '▼', order.busy || place === count - 1, () => {
		void order.moveTo(row, place + 1, 'down');
	})}
	{@render control(row, 'place', '…', order.busy || count < 2, () => {
		placing = placing === row.id ? null : row.id;
		void focusRow(row.id, placing ? 'number' : 'place');
	})}
	{#if placing === row.id}
		<input
			data-do="number"
			type="number"
			min="1"
			max={count}
			value={place + 1}
			aria-label="Place of {row.name}, 1 to {count}"
			onkeydown={(e) => typed(e, row)}
		/>
	{/if}
{/snippet}

<section aria-label={caption} data-testid="arrange">
	<div class="tools">
		<p class="muted">
			Everybody sees this order. Each move is saved at once.
			<span class="sr-only">
				On a handle, Space lifts a row, the arrow keys move it, Space puts it down, Escape puts it
				back.
			</span>
		</p>
		<label>
			Find a row
			<input type="search" maxlength="256" bind:value={find} disabled={order.lifted !== null} />
		</label>
	</div>
	<div class="said" data-testid="arrange-status">
		<button
			type="button"
			aria-disabled={order.numbered === 0 || order.busy}
			title={order.numbered === 0 ? 'No row has a number: this is the standard order.' : null}
			onclick={() => void order.clear()}
		>
			Clear our order
		</button>
		{#if order.said}
			<span>{order.said}</span>
			{#if order.undo}
				<button type="button" disabled={order.busy} onclick={order.takeBack}>Undo</button>
			{/if}
		{/if}
	</div>
	{#if order.refused}
		<div class="notice t-message t-error" role="alert" data-testid="arrange-refused">
			<strong>Not saved.</strong>
			{order.refused}
		</div>
	{/if}
	<div class="table-wrap">
		<table class="density-compact">
			<caption class="sr-only">{caption}</caption>
			<thead>
				<tr>
					<th scope="col">Order</th>
					<th scope="col">Name</th>
					<th scope="col">About</th>
					<th scope="col" class="num">Number</th>
					{#if mark}<th scope="col">Mark</th>{/if}
				</tr>
			</thead>
			<tbody bind:this={body}>
				{#each matching.slice(0, shown) as row, i (row.id)}
					{#if matching[i - 1]?.band !== row.band}
						<tr class="band"><th scope="colgroup" colspan={mark ? 5 : 4}>{row.band}</th></tr>
					{/if}
					<tr
						data-row={row.id}
						data-name={row.name}
						class={{ 't-selected': order.lifted === row.id }}
					>
						<td class="order">
							{@render controls(row, order.placeOf(row), order.bandOf(row).length)}
						</td>
						<th scope="row">{row.name}</th>
						<td>{row.about}</td>
						<td class="num">{row.number ?? '—'}</td>
						{#if mark}<td>{@render mark(row)}</td>{/if}
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
	{#if matching.length === 0}<p class="muted">No row matches.</p>{/if}
	{#if matching.length > shown}
		<p>
			<button type="button" onclick={() => (shown += ROWS)}>
				Show {Math.min(ROWS, matching.length - shown)} more of {matching.length - shown}
			</button>
			<span class="muted">Or find a row, and move it to a place.</span>
		</p>
	{/if}
</section>

<style>
	.tools {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 1.2rem;
		align-items: center;
	}
	.tools p {
		margin: 0;
	}
	.said {
		min-height: 1.9rem;
	}
	.said button {
		margin-right: 0.5rem;
		padding: 0.1rem 0.6rem;
	}
	[aria-disabled='true'] {
		opacity: 0.65;
	}
	table {
		width: auto;
		min-width: min(100%, 45rem);
	}
	.order {
		white-space: nowrap;
	}
	.order button {
		min-width: 1.9rem;
		min-height: 1.7rem;
		padding: 0;
		line-height: 1;
	}
	.order input {
		width: 5rem;
		padding-block: 0.1rem;
	}
	.handle {
		cursor: grab;
		/* A finger on the handle drags the row and does not scroll the page. */
		touch-action: none;
	}
	th[scope='row'] {
		overflow-wrap: anywhere;
		white-space: normal;
	}
	.band th {
		background: var(--surface-alt);
		color: var(--ink-secondary);
		font-size: 0.87em;
	}
</style>
