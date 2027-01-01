<!--
@component
The device list's controls (12.3), in one row (E.59 #10): search, state, site, and **More
filters**, which opens the rest: one state, as the overview counts them (E.62 #7), freshness, region, tag, group, collector, carrier, operator, and
admin state; with two collectors, the devices that one alone reaches now, and those that are not On at each (E.88); retired devices; page size; density; and the hardware columns, off at first (E.46 #67). Operators come from hirdir, so their filter shows only
where a device has one (META-016).

Every control is a labelled native form control, so it is reachable and
operable by keyboard. A change calls `onChange` with the whole filter set;
the page writes it to the URL, so the view can be bookmarked.

Example: `<DeviceFilters filters={f} options={o} operators={[]} onChange={apply} />`
-->
<script lang="ts">
	import type { DeviceQuery } from '#lib/query/reads.ts';
	import {
		ADMIN_STATE_LABELS,
		ADMIN_STATES,
		DEVICE_STATES,
		PAGE_SIZES,
		type FilterOptions
	} from '#lib/state/filters.ts';
	import MoreFilters from './MoreFilters.svelte';

	interface Props {
		filters: DeviceQuery;
		options: FilterOptions;
		compact: boolean;
		/** Shows the maker's one name (E.76), and each device's PID and serial number. */
		hardware: boolean;
		/** The operators that run devices; hirdir gives them. */
		operators: string[];
		onChange: (next: DeviceQuery, compact: boolean, hardware: boolean) => void;
	}

	const { filters, options, compact, hardware, operators, onChange }: Props = $props();
	// svelte-ignore state_referenced_locally
	let search = $state(filters.search ?? '');
	let open = $state(false);
	/** The filters in use that the row does not show. */
	const used = $derived(
		(filters.freshness?.length ? 1 : 0) +
			(filters.state?.length ? 1 : 0) +
			(filters.include_retired ? 1 : 0) +
			(filters.reached_by_one ? 1 : 0) +
			(filters.not_on_everywhere ? 1 : 0) +
			(
				['region', 'tag', 'group', 'collector', 'carrier', 'operator', 'admin_state'] as const
			).filter((name) => filters[name]).length
	);
	// The address follows a moment later: Enter in a box changes that field, then submits the form.
	let chosen = $derived(filters);
	// A label from an old address may be nobody's now, or differ in capitals; it stays a choice.
	const choices = $derived([
		...new Set([...operators, ...(filters.operator ? [filters.operator] : [])])
	]);
	const buckets = [
		['attention', 'Attention'],
		['active', 'Active'],
		['offline', 'Offline/Retired']
	] as const;
	const freshness = [
		['fresh', 'Fresh'],
		['stale', 'Stale'],
		['never', 'Never observed']
	] as const;

	/** What only a pair of collectors can say of a device (E.88). */
	const pair = [
		['reached_by_one', 'Reached by one collector only'],
		['not_on_everywhere', 'Not On everywhere']
	] as const;

	/**
	 * Apply one changed field.
	 *
	 * @param patch - The changed filters.
	 */
	function set(patch: Partial<DeviceQuery>): void {
		chosen = { ...chosen, ...patch };
		onChange(chosen, compact, hardware);
	}

	/**
	 * Toggle one value of a repeatable filter.
	 *
	 * @param list - Current values.
	 * @param value - The value toggled.
	 * @returns The new list.
	 */
	function toggle<T>(list: T[] | undefined, value: T): T[] {
		const now = list ?? [];
		return now.includes(value) ? now.filter((v) => v !== value) : [...now, value];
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
			<option value="">Any</option>
			{#each list as item (item.id)}<option value={item.id}>{item.name}</option>{/each}
		</select>
	</label>
{/snippet}

<form
	class="filters"
	aria-label="Device filters"
	onsubmit={(e) => {
		e.preventDefault();
		set({ search: search.trim() });
	}}
>
	<div class="row">
		<label>Search <input type="search" maxlength="256" bind:value={search} /></label>
		<button type="submit">Apply</button>
		<fieldset class="row">
			<legend>State</legend>
			{#each buckets as [value, text] (value)}
				<label>
					<input
						type="checkbox"
						checked={filters.bucket?.includes(value)}
						onchange={() => set({ bucket: toggle(filters.bucket, value) })}
					/>
					{text}
				</label>
			{/each}
		</fieldset>
		{@render choice('site', 'Site', options.sites)}
		<MoreFilters {used} {open} onToggle={() => (open = !open)} />
	</div>
	{#if open}
		<div class="row t-panel more" data-testid="more-filters-panel">
			<fieldset class="row">
				<legend>State in detail</legend>
				{#each DEVICE_STATES as [value, text] (value)}
					<label>
						<input
							type="checkbox"
							checked={filters.state?.includes(value)}
							onchange={() => set({ state: toggle(filters.state, value) })}
						/>
						{text}
					</label>
				{/each}
			</fieldset>
			<fieldset class="row">
				<legend>Freshness</legend>
				{#each freshness as [value, text] (value)}
					<label>
						<input
							type="checkbox"
							checked={filters.freshness?.includes(value)}
							onchange={() => set({ freshness: toggle(filters.freshness, value) })}
						/>
						{text}
					</label>
				{/each}
			</fieldset>
			{@render choice('region', 'Region', options.regions)}
			{@render choice('tag', 'Tag', options.tags)}
			{@render choice('group', 'Group', options.groups)}
			{@render choice('collector', 'Collector', options.collectors)}
			{#each pair as [key, text] (key)}
				{#if options.collectors.length > 1 || filters[key]}
					<label>
						<input
							type="checkbox"
							checked={filters[key]}
							onchange={(e) => set({ [key]: e.currentTarget.checked || undefined })}
						/>
						{text}
					</label>
				{/if}
			{/each}
			<label>
				Carrier
				<input
					value={filters.carrier ?? ''}
					maxlength="256"
					onchange={(e) => set({ carrier: e.currentTarget.value.trim() || null })}
				/>
			</label>
			{#if choices.length > 0}
				<label>
					Operator
					<select
						value={filters.operator ?? ''}
						onchange={(e) => set({ operator: e.currentTarget.value || null })}
					>
						<option value="">Any</option>
						{#each choices as name (name)}<option value={name}>{name}</option>{/each}
					</select>
				</label>
			{/if}
			<label>
				Admin state
				<select
					value={filters.admin_state ?? ''}
					onchange={(e) =>
						set({ admin_state: (e.currentTarget.value || null) as DeviceQuery['admin_state'] })}
				>
					<option value="">Any</option>
					{#each ADMIN_STATES as s (s)}<option value={s}>
							{ADMIN_STATE_LABELS[s]}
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
			<label>
				Rows per page
				<select
					value={String(filters.limit)}
					onchange={(e) => set({ limit: Number(e.currentTarget.value) })}
				>
					{#each PAGE_SIZES as n (n)}<option value={String(n)}>{n}</option>{/each}
				</select>
			</label>
			<label>
				<input
					type="checkbox"
					checked={compact}
					onchange={(e) => onChange(chosen, e.currentTarget.checked, hardware)}
				/> Compact rows
			</label>
			<label>
				<input
					type="checkbox"
					checked={hardware}
					onchange={(e) => onChange(chosen, compact, e.currentTarget.checked)}
				/> Show hardware
			</label>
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
	fieldset {
		border: none;
		padding: 0;
		margin: 0;
	}
	/* In the row with its boxes, not in a line of its own. */
	legend {
		float: left;
		font-weight: 600;
		padding: 0;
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
