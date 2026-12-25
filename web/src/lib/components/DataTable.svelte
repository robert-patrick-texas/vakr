<!--
@component
A table of server-ordered rows on TanStack Table, with sortable headers that say their state
(12.3, 12.8, 12.9; ADR-035 decision 7; E.59).

The API orders and pages every list (API-005), so sorting is manual: a
sortable header is a button that asks the page to change the server's
`sort` parameter, and the header carries `aria-sort`. The change is
announced in words (for example "Sorted by Name, A to Z"). A column with two
values has a button for each order in its head. Rows are keyed by UUID, so a
refresh updates cells in place and keeps keyboard focus. With `more`, a button at
the start of each row opens the rest of it in a row below.

Example:
```svelte
<DataTable caption="Devices" rows={page.rows} {columns} rowKey={(r) => r.device_id}
  sort="status" onSort={(key) => setSort(key)} />
```
-->
<script lang="ts" generics="T extends RowData">
	import {
		createTable,
		FlexRender,
		renderSnippet,
		rowSortingFeature,
		tableFeatures,
		type ColumnDef,
		type RowData
	} from '@tanstack/svelte-table';
	import type { Snippet } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { inKiosk, scrollRegion } from '#lib/state/kiosk-context.ts';
	import { ariaSort, sortedBy, sortsOf, type Column, type Sort } from './table.ts';

	interface Props {
		caption: string;
		rows: T[];
		columns: Column<T>[];
		rowKey: (row: T) => string;
		/** The keys of the rows that are ticked, which show it as a whole. */
		selected?: string[];
		sort?: string | null;
		onSort?: (key: string) => void;
		compact?: boolean;
		hideCaption?: boolean;
		/** Draws the rest of a row, in a row that opens under it. */
		more?: Snippet<[T]>;
		/** Names a row for the button that opens the rest of it, with `more`. */
		rowName?: (row: T) => string;
	}

	const {
		caption,
		rows,
		columns,
		rowKey,
		selected = [],
		sort = null,
		onSort,
		compact = false,
		hideCaption = false,
		more,
		rowName = rowKey
	}: Props = $props();

	const kiosk = inKiosk();
	const features = tableFeatures({ rowSortingFeature });
	/** The rows whose rest is open. */
	const open = new SvelteSet<string>();
	// The page passes a constant column list, so the definitions are built once.
	// svelte-ignore state_referenced_locally
	const fixed = columns;
	const byId = new Map(fixed.map((c) => [c.id, c]));
	const defs: ColumnDef<typeof features, T>[] = fixed.map((c) => ({
		id: c.id,
		header: c.header,
		enableSorting: sortsOf(c).length > 0,
		accessorFn: (row: T) => rowKey(row),
		cell: (ctx) => renderSnippet(c.cell, ctx.row.original)
	}));
	const table = createTable({
		features,
		columns: defs,
		get data() {
			return rows;
		},
		getRowId: (row: T) => rowKey(row),
		manualSorting: true,
		state: {
			get sorting() {
				const active = fixed.find((c) => sortsOf(c).some((s) => s.key === sort));
				return active ? [{ id: active.id, desc: ariaSort(active, sort) === 'descending' }] : [];
			}
		}
	});

	/**
	 * Ask the page for another order, and say so.
	 *
	 * @param chosen - The order.
	 */
	function choose(chosen: Sort): void {
		onSort?.(chosen.key);
		announce(sortedBy(chosen));
	}

	/**
	 * Open or close the rest of a row.
	 *
	 * @param id - The row's key.
	 */
	function toggle(id: string): void {
		if (!open.delete(id)) open.add(id);
	}
</script>

{#snippet sorter(s: Sort, several: boolean)}
	<button
		type="button"
		class="sort"
		aria-label={s.name}
		aria-pressed={several ? s.key === sort : undefined}
		onclick={() => choose(s)}
	>
		{s.label}<span class="arrow" aria-hidden="true">{s.key === sort ? '▾' : '↕'}</span>
	</button>
{/snippet}

{#snippet heading(column: Column<T>)}
	{const sorts = $derived(onSort ? sortsOf(column) : [])}
	{const main = $derived(sorts.find((s) => s.label === column.header))}
	{const rest = $derived(sorts.filter((s) => s !== main))}
	{#if main}{@render sorter(main, sorts.length > 1)}{:else}<span class="title">
			{column.header}
		</span>{/if}
	{#if rest.length > 0}
		<div class="under">
			{#each rest as s (s.key)}{@render sorter(s, sorts.length > 1)}{/each}
		</div>
	{:else if column.under}
		<div class="under">{column.under}</div>
	{/if}
{/snippet}

<div class="table-wrap" {...scrollRegion(kiosk, caption)}>
	<table class={{ 'density-compact': compact }}>
		<caption class={{ 'sr-only': hideCaption }}>{caption}</caption>
		<thead>
			{#each table.getHeaderGroups() as group (group.id)}
				<tr>
					{#if more}<th scope="col"><span class="sr-only">More</span></th>{/if}
					{#each group.headers as header (header.id)}
						{const column = $derived(byId.get(header.column.id))}
						<th scope="col" aria-sort={ariaSort(column, sort)} class={{ num: column?.numeric }}>
							{#if column?.head}{@render column.head()}
							{:else if column}{@render heading(column)}{/if}
						</th>
					{/each}
				</tr>
			{/each}
		</thead>
		<tbody>
			{#each table.getRowModel().rows as row (row.id)}
				<!-- On a wall a row that does not fit is hidden and counted (E.62 #30). -->
				<tr class={{ 't-selected': selected.includes(row.id) }} data-fit={kiosk ? '' : undefined}>
					{#if more}
						<td>
							<button
								type="button"
								class="open"
								aria-expanded={open.has(row.id)}
								aria-label="More about {rowName(row.original)}"
								onclick={() => toggle(row.id)}
							>
								<span aria-hidden="true">{open.has(row.id) ? '▾' : '▸'}</span>
							</button>
						</td>
					{/if}
					{#each row.getAllCells() as cell (cell.id)}
						{const column = $derived(byId.get(cell.column.id))}
						{#if column?.rowHeader}
							<th scope="row"><FlexRender {cell} /></th>
						{:else}
							<td class={{ num: column?.numeric }}><FlexRender {cell} /></td>
						{/if}
					{/each}
				</tr>
				{#if more && open.has(row.id)}
					<tr class="rest" data-more>
						<td></td>
						<td colspan={fixed.length}>{@render more(row.original)}</td>
					</tr>
				{/if}
			{/each}
		</tbody>
	</table>
</div>

<style>
	/* Two values to a cell and a name of 45 characters fit a laptop at this size (E.59 #1, #4). */
	table {
		font-size: 0.88em;
	}
	th,
	td {
		padding-inline: 0.25rem;
	}
	/* At least 24 px high and wide: two orders stand close together in a head (WCAG 2.5.8). */
	.sort,
	.open {
		background: none;
		border: none;
		padding: 0;
		min-width: 24px;
		min-height: 24px;
		color: inherit;
	}
	.sort {
		font-weight: 600;
		text-align: inherit;
	}
	/* The button is a little higher than a line of text: it does not push the row's words down. */
	.open {
		margin: -2px 0;
	}
	/* Each line of a head is as high as a button, so that the lines of all heads agree. */
	.title,
	.under {
		display: flex;
		align-items: center;
		min-height: 24px;
	}
	.under {
		gap: 0.4em;
		font-size: 0.92em;
		font-weight: 400;
		color: var(--ink-secondary);
	}
	.under .sort {
		font-weight: 400;
	}
	.num :is(.title, .under) {
		justify-content: flex-end;
	}
	.arrow {
		margin-left: 0.2em;
	}
	/* A cell that names its row is no heading of a column. */
	tbody th {
		font-weight: inherit;
		white-space: normal;
	}
</style>
