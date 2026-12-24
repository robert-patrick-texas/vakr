<!--
@component
The interface list's controls (12.5), in one row (E.59 #10): search, the port's state (with `states`), site, tier, and **More
filters**, which opens the rest: region, tag, group, the position whose values are shown, carrier,
WAN, and lifecycle; retired interfaces; "not yet classified" (META-013, with `classify`); and page
size.

Example: `<InterfaceFilters filters={f} options={o} onChange={apply} />`
-->
<script lang="ts">
	import { TIER_VALUES, TIERS } from '#lib/format/tiers.ts';
	import type { InterfaceQuery } from '#lib/query/reads.ts';
	import { LINK_WORDS, PAGE_SIZES, type FilterOptions } from '#lib/state/filters.ts';
	import MoreFilters from './MoreFilters.svelte';

	interface Props {
		filters: InterfaceQuery;
		options: FilterOptions;
		onChange: (next: InterfaceQuery) => void;
		/** Rankings have no search text or page size. */
		ranking?: boolean;
		/** Every row is a WAN circuit, so there is nothing to choose. */
		circuits?: boolean;
		/** Offer the port's state (E.59 #7); only the interface list has it. */
		states?: boolean;
		/** Offer the "not yet classified" filter (META-013); only the interface list has it. */
		classify?: boolean;
	}

	const {
		filters,
		options,
		onChange,
		ranking = false,
		circuits = false,
		states = false,
		classify = false
	}: Props = $props();
	// svelte-ignore state_referenced_locally
	let search = $state(filters.search ?? '');
	let open = $state(false);
	/** The filters in use that the row does not show. */
	const used = $derived(
		(
			['region', 'tag', 'group', 'collector', 'carrier', 'lifecycle', 'include_retired'] as const
		).filter((name) => filters[name]).length +
			(!circuits && filters.wan !== undefined ? 1 : 0) +
			(classify && filters.unclassified ? 1 : 0)
	);
	// The address follows a moment later: Enter in a box changes that field, then submits the form.
	let chosen = $derived(filters);

	/**
	 * Apply one changed field.
	 *
	 * @param patch - The changed filters.
	 */
	function set(patch: Partial<InterfaceQuery>): void {
		chosen = { ...chosen, ...patch };
		onChange(chosen);
	}
</script>

{#snippet choice(
	key: 'region' | 'site' | 'tag' | 'group' | 'collector',
	text: string,
	list: { id: string; name: string }[]
)}
	<label>
		{text}
		<select
			value={filters[key] ?? ''}
			onchange={(e) => set({ [key]: e.currentTarget.value || null })}
		>
			<option value="">{key === 'collector' ? 'Local collector' : 'Any'}</option>
			{#each list as item (item.id)}<option value={item.id}>{item.name}</option>{/each}
		</select>
	</label>
{/snippet}

<form
	class="filters"
	aria-label="Interface filters"
	onsubmit={(e) => {
		e.preventDefault();
		set({ search: search.trim() });
	}}
>
	<div class="row">
		{#if !ranking}
			<label>
				Search
				<input
					type="search"
					maxlength="256"
					placeholder="Name, alias, carrier, circuit…"
					title="Device, name, alias, description, carrier, circuit or site"
					bind:value={search}
				/>
			</label>
			<button type="submit">Apply</button>
		{/if}
		{#if states}
			<label>
				State
				<select
					value={filters.state ?? ''}
					onchange={(e) =>
						set({ state: (e.currentTarget.value || null) as InterfaceQuery['state'] })}
				>
					<option value="">Any</option>
					{#each LINK_WORDS as word (word)}<option value={word}>{word}</option>{/each}
				</select>
			</label>
		{/if}
		{@render choice('site', 'Site', options.sites)}
		<label>
			Tier
			<select
				value={filters.interest ?? ''}
				onchange={(e) =>
					set({ interest: (e.currentTarget.value || null) as InterfaceQuery['interest'] })}
			>
				<option value="">Any</option>
				{#each TIER_VALUES as tier (tier)}<option value={tier}>{TIERS[tier]}</option>{/each}
			</select>
		</label>
		<MoreFilters {used} {open} onToggle={() => (open = !open)} />
	</div>
	{#if open}
		<div class="row t-panel more" data-testid="more-filters-panel">
			{@render choice('region', 'Region', options.regions)}
			{@render choice('tag', 'Tag', options.tags)}
			{@render choice('group', 'Group', options.groups)}
			{@render choice('collector', 'Values from', options.collectors)}
			<label>
				Carrier
				<input
					value={filters.carrier ?? ''}
					maxlength="256"
					onchange={(e) => set({ carrier: e.currentTarget.value.trim() || null })}
				/>
			</label>
			{#if !circuits}
				<label>
					WAN
					<select
						value={filters.wan === true ? 'true' : filters.wan === false ? 'false' : ''}
						onchange={(e) => {
							const v = e.currentTarget.value;
							set({ wan: v === 'true' ? true : v === 'false' ? false : undefined });
						}}
					>
						<option value="">Any</option>
						<option value="true">WAN circuits only</option>
						<option value="false">Not WAN circuits</option>
					</select>
				</label>
			{/if}
			<label>
				Lifecycle
				<select
					value={filters.lifecycle ?? ''}
					onchange={(e) =>
						set({ lifecycle: (e.currentTarget.value || null) as InterfaceQuery['lifecycle'] })}
				>
					<option value="">Any but retired</option>
					{#each ['active', 'inactive', 'stale', 'retired'] as l (l)}<option value={l}>
							{l}
						</option>{/each}
				</select>
			</label>
			<label>
				<input
					type="checkbox"
					checked={filters.include_retired}
					onchange={(e) => set({ include_retired: e.currentTarget.checked })}
				/> Include retired
			</label>
			{#if classify}
				<label>
					<input
						type="checkbox"
						checked={filters.unclassified === true}
						onchange={(e) => set({ unclassified: e.currentTarget.checked || undefined })}
					/> Only not yet classified
				</label>
			{/if}
			{#if !ranking}
				<label>
					Rows per page
					<select
						value={String(filters.limit)}
						onchange={(e) => set({ limit: Number(e.currentTarget.value) })}
					>
						{#each PAGE_SIZES as n (n)}<option value={String(n)}>{n}</option>{/each}
					</select>
				</label>
			{/if}
		</div>
	{/if}
</form>

<style>
	.filters {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 0.4rem;
		margin-bottom: 0.4rem;
	}
	.more {
		padding: 0.5rem 0.75rem;
	}
	/* A site's choice names its region's path, which is far longer than the row has room for. */
	select {
		max-width: 13rem;
	}
	label {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
	}
</style>
