<!--
@component
The interface list's controls (12.5): search; region, site, tag, group, carrier, WAN, interest, and
lifecycle filters; retired interfaces; "not yet classified" (META-013, with `classify`); the
position whose values are shown; page size.

Example: `<InterfaceFilters filters={f} options={o} onChange={apply} />`
-->
<script lang="ts">
	import { TIER_VALUES, TIERS } from '#lib/format/tiers.ts';
	import type { InterfaceQuery } from '#lib/query/reads.ts';
	import { PAGE_SIZES, type FilterOptions } from '#lib/state/filters.ts';

	interface Props {
		filters: InterfaceQuery;
		options: FilterOptions;
		onChange: (next: InterfaceQuery) => void;
		/** Rankings have no search text or page size. */
		ranking?: boolean;
		/** Every row is a WAN circuit, so there is nothing to choose. */
		circuits?: boolean;
		/** Offer the "not yet classified" filter (META-013); only the interface list has it. */
		classify?: boolean;
	}

	const {
		filters,
		options,
		onChange,
		ranking = false,
		circuits = false,
		classify = false
	}: Props = $props();
	// svelte-ignore state_referenced_locally
	let search = $state(filters.search ?? '');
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

<form
	class="filters"
	aria-label="Interface filters"
	onsubmit={(e) => {
		e.preventDefault();
		set({ search: search.trim() });
	}}
>
	{#if !ranking}
		<div class="row">
			<label>
				Search name, alias, description, carrier, circuit
				<input type="search" maxlength="256" bind:value={search} />
			</label>
			<button type="submit">Apply</button>
		</div>
	{/if}
	<div class="row">
		{#each [['region', 'Region', options.regions], ['site', 'Site', options.sites], ['tag', 'Tag', options.tags], ['group', 'Group', options.groups], ['collector', 'Values from', options.collectors]] as const as [key, text, list] (key)}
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
		{/each}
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
			Interest
			<select
				value={filters.interest ?? ''}
				onchange={(e) =>
					set({ interest: (e.currentTarget.value || null) as InterfaceQuery['interest'] })}
			>
				<option value="">Any</option>
				{#each TIER_VALUES as tier (tier)}<option value={tier}>{TIERS[tier]}</option>{/each}
			</select>
		</label>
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
</form>

<style>
	.filters {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 0.4rem;
		margin-bottom: 0.6rem;
	}
	label {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
	}
</style>
