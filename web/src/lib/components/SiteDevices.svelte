<!--
@component
The devices of one site: **Split** has the list at the left and the chosen device at the right, **Rows**
opens a device in its place (UI-005, UI-009, UI-013; Appendix E.62 #9 to #12, #15 and #18).

The address holds the view, the order and the chosen device; the browser keeps the view. The list keeps
its order while a person is in it. **Arrange** is there in our order alone, and says so elsewhere.

Example: `<SiteDevices site={site} answer={devices} />`
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { SvelteMap, SvelteSet } from 'svelte/reactivity';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { canSetOrder } from '#lib/api/session.svelte.ts';
	import type { SiteOut } from '#lib/api/types.ts';
	import SiteArrange from '#lib/arrange/SiteArrange.svelte';
	import { devicesHref, query as qs } from '#lib/links.ts';
	import type { SiteDevices as Answer } from '#lib/query/reads-sites.ts';
	import { SHOWN_AT_ONCE, SITE_SORTS, folded, type DeviceGroup } from '#lib/sites/groups.ts';
	import { HeldList } from '#lib/sites/held.svelte.ts';
	import { asChoice, keepChoice, keptChoice } from '#lib/state/choice.ts';
	import { rangeParams, readRange } from '#lib/state/range.ts';
	import { leavesTrail, type TrailRow } from '#lib/state/trail.ts';
	import DeviceGlance from './DeviceGlance.svelte';
	import DeviceList from './DeviceList.svelte';
	import DeviceRows from './DeviceRows.svelte';
	import ViewSwitch from './ViewSwitch.svelte';

	const VIEWS = [
		['split', 'Split'],
		['rows', 'Rows']
	] as const;
	type View = (typeof VIEWS)[number][0];
	const VIEW_KEY = 'vakr.site';

	interface Props {
		site: SiteOut;
		answer: Answer;
	}

	const { site, answer }: Props = $props();
	const params = $derived(page.url.searchParams);
	let kept = $state<View>(
		keptChoice(
			VIEW_KEY,
			VIEWS.map(([v]) => v),
			'split'
		)
	);
	const view = $derived(
		asChoice(
			params.get('view'),
			VIEWS.map(([v]) => v)
		) ?? kept
	);
	const sort = $derived(
		asChoice(
			params.get('sort'),
			SITE_SORTS.map(([s]) => s)
		) ?? 'worst'
	);
	const range = $derived(rangeParams(readRange(params)));
	let find = $state('');
	let arranging = $state(false);
	const list = new HeldList(
		() => folded(answer.rows, sort, find),
		() => answer.rows,
		() => `${sort} ${find}`
	);
	const open = new SvelteSet<string>();
	const more = new SvelteMap<string, number>();
	// What a person looks for is shown wherever it is.
	const isOpen = (g: DeviceGroup) => g.title === null || find.trim() !== '' || open.has(g.key);
	const shownOf = (g: DeviceGroup) =>
		g.title === null ? g.rows.length : (more.get(g.key) ?? SHOWN_AT_ONCE);
	const lists = {
		isOpen,
		shownOf,
		onToggle: (g: DeviceGroup) => void (open.delete(g.key) || open.add(g.key)),
		onMore: (g: DeviceGroup) => void more.set(g.key, shownOf(g) + SHOWN_AT_ONCE)
	};
	const byId = $derived(new Map(answer.rows.map((r) => [r.device_id, r])));
	const asked = $derived(byId.get(params.get('device') ?? '') ?? null);
	const first = $derived((list.groups.find(isOpen) ?? list.groups[0])?.rows[0] ?? null);
	/** Split always shows one device: the first of the list until a person chooses. */
	const chosen = $derived(view === 'split' ? (asked ?? first) : asked);
	const words = $derived(SITE_SORTS.find(([s]) => s === sort)?.[1] ?? '');
	const found = $derived(list.groups.reduce((n, g) => n + g.rows.length, 0));

	/**
	 * Write a choice to the address, and keep the rest of it.
	 *
	 * @param next - The parts that change; null takes one away.
	 */
	function navigate(next: Record<string, string | null>): void {
		const now = Object.fromEntries(params.entries());
		void goto(`/sites/${site.id}${qs({ ...now, ...next })}`, { replace: true, reset: false });
	}
</script>

<!-- Below the list and in sight: above it, it would push the rows from under the pointer. -->
{#snippet held()}
	<p class="held" role="status" data-testid="order-held">
		{#if list.waits}
			<span class="t-panel">
				The order is held while you are in the list.
				<button type="button" onclick={list.renew}>Show the new order</button>
			</span>
		{/if}
	</p>
{/snippet}

<div class="tools">
	<h2 id="devices-h">Devices</h2>
	<ViewSwitch
		label="View"
		choices={VIEWS}
		value={view}
		onChoose={(next) => {
			kept = next;
			keepChoice(VIEW_KEY, next);
			navigate({ view: next });
		}}
	/>
	<ViewSwitch
		label="Sort"
		choices={SITE_SORTS}
		value={sort}
		onChoose={(next) => {
			arranging = false;
			navigate({ sort: next === 'worst' ? null : next });
		}}
	/>
	<label class="find">
		<span class="sr-only">Find a device here</span>
		<input
			type="search"
			placeholder="Find a device here"
			maxlength="256"
			bind:value={find}
			disabled={arranging}
		/>
	</label>
	<span class="sr-only" role="status">{find.trim() ? `${found} found` : ''}</span>
	{#if canSetOrder() && answer.rows.length > 1}
		<span class="arrange">
			{#if sort !== 'ours'}
				<span class="muted" id="arrange-why">
					Arrange works in <button type="button" onclick={() => navigate({ sort: 'ours' })}>
						our order
					</button>
				</span>
			{/if}
			<button
				type="button"
				aria-pressed={arranging}
				aria-disabled={sort !== 'ours'}
				aria-describedby={sort === 'ours' ? undefined : 'arrange-why'}
				onclick={() => {
					if (sort === 'ours') arranging = !arranging;
					else announce('Arrange works in our order.');
				}}
			>
				{arranging ? 'Done' : 'Arrange'}
			</button>
		</span>
	{/if}
</div>
{#if answer.cut}
	<p class="notice t-message t-attention" role="status">
		This page has the first {answer.rows.length.toLocaleString('en')} devices of this site. The
		<a href={devicesHref({ site: site.id })}>list of its devices</a> has them all.
	</p>
{/if}
{#if arranging && sort === 'ours'}
	<SiteArrange {site} rows={answer.rows} />
{:else if found === 0}
	<p class="notice t-message t-neutral" data-state="empty">No device here matches “{find}”.</p>
{:else}
	<div
		{@attach leavesTrail('device', () => ({
			label: `${words} at ${site.name}`,
			href: `/sites/${site.id}${page.url.search}`,
			rows: list.groups.flatMap((g) => g.rows.map((r): TrailRow => [r.device_id, r.name]))
		}))}
	>
		{#if view === 'split'}
			<div class="split">
				<div {@attach list.watch}>
					<DeviceList
						groups={list.groups}
						chosen={chosen?.device_id ?? null}
						onChoose={(device) => navigate({ device })}
						{...lists}
					/>
					{@render held()}
				</div>
				{#if chosen}
					{#key chosen.device_id}
						<div class="t-panel card"><DeviceGlance row={chosen} params={range} /></div>
					{/key}
				{/if}
			</div>
		{:else}
			<div {@attach list.watch}>
				<DeviceRows
					groups={list.groups}
					chosen={chosen?.device_id ?? null}
					params={range}
					onChoose={(device) => navigate({ device })}
					{...lists}
				/>
				{@render held()}
			</div>
		{/if}
	</div>
{/if}

<style>
	.tools {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 1.1rem;
		align-items: center;
		margin: 0.6rem 0 0.4rem;
	}
	h2 {
		margin: 0;
	}
	.find input {
		padding-block: 0.15rem;
	}
	.arrange {
		display: inline-flex;
		gap: 0.6rem;
		align-items: center;
		margin-left: auto;
		font-size: 0.93rem;
	}
	.arrange button {
		padding: 0.15rem 0.6rem;
	}
	[aria-disabled='true'] {
		opacity: 0.65;
	}
	.held {
		position: sticky;
		bottom: 0.3rem;
		margin: 0;
		font-size: 0.87rem;
	}
	.held span {
		display: inline-block;
		margin-top: 0.3rem;
		padding: 0.2rem 0.6rem;
	}
	.held button {
		padding: 0.1rem 0.5rem;
	}
	.split {
		display: grid;
		grid-template-columns: 22rem minmax(0, 1fr);
		gap: 0.8rem;
		align-items: start;
	}
	@media (max-width: 60rem) {
		.split {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
