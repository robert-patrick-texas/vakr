<!--
@component
The device list's controls (12.3): search; status, freshness, region, site, tag, group, collector,
carrier, operator, and admin-state filters; retired devices; page size; density; and the
hardware columns, off at first (E.46 #67). Operators come from hirdir, so their filter shows only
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
		PAGE_SIZES,
		type FilterOptions
	} from '#lib/state/filters.ts';

	interface Props {
		filters: DeviceQuery;
		options: FilterOptions;
		compact: boolean;
		/** Shows the vendor, PID and serial number that each device reports. */
		hardware: boolean;
		/** The operators that run devices; hirdir gives them. */
		operators: string[];
		onChange: (next: DeviceQuery, compact: boolean, hardware: boolean) => void;
	}

	const { filters, options, compact, hardware, operators, onChange }: Props = $props();
	// svelte-ignore state_referenced_locally
	let search = $state(filters.search ?? '');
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
	</div>
	<fieldset class="row">
		<legend>Status</legend>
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
	<div class="row">
		{#each [['region', 'Region', options.regions], ['site', 'Site', options.sites], ['tag', 'Tag', options.tags], ['group', 'Group', options.groups], ['collector', 'Collector', options.collectors]] as const as [key, text, list] (key)}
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
</form>

<style>
	.filters {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 0.4rem;
		margin-bottom: 0.6rem;
	}
	fieldset {
		border: 1px solid var(--border);
		border-radius: var(--radius);
		padding: 0.2rem 0.6rem;
		margin: 0;
	}
	legend {
		font-weight: 600;
		padding: 0 0.3rem;
	}
	label {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
	}
</style>
