<!--
@component
Interfaces chosen one by one: the circuits of stacked bands, or those of a section "one by one"
(UI-004; Appendix E.61 #9, E.63 #9).

They keep the order in which they were chosen: the first circuit is at the bottom of a stack. For
bands, one choice adds the WAN circuits of a site. It never takes out what was chosen before, and it says so when
they do not all fit.

Example: `<InterfacePicker bind:interfaces={w.interfaces} {names} most={4} circuits />`
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import { createQuery } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import Combobox from '#lib/components/Combobox.svelte';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { interfacesQuery } from '#lib/query/reads.ts';

	interface Props {
		interfaces: string[];
		/** Interface UUID to "device name", from the preview. */
		names: Record<string, string>;
		most: number;
		/** Offers the WAN circuits of a site. */
		circuits?: boolean;
	}

	let { interfaces = $bindable(), names, most, circuits = false }: Props = $props();
	/** Interfaces that a search offers. */
	const FOUND = 20;
	/** Circuits of one site that are looked at: more than a stack ever holds. */
	const OF_SITE = 50;
	const id = $props.id();
	let term = $state('');
	let site = $state('');
	/** What came of the last choice of a site. */
	let said = $state('');
	/** The names of those that were chosen here, before the first preview names them. */
	const mine = $state<Record<string, string>>({});
	const catalog = filterOptions();
	const found = createQuery(() => ({
		...interfacesQuery({ search: term, limit: FOUND }),
		refetchInterval: false as const,
		enabled: term !== ''
	}));
	const wan = createQuery(() => ({
		...interfacesQuery({ site, wan: true, limit: OF_SITE }),
		enabled: site !== ''
	}));
	const what = $derived(circuits ? 'circuit' : 'interface');
	const full = $derived(interfaces.length >= most);
	const options = $derived(
		(term === '' ? [] : (found.data?.rows ?? []))
			.filter((r) => !interfaces.includes(r.ref.interface_id))
			.map(({ ref: r }) => ({
				key: r.interface_id,
				label: `${r.device} ${r.name}`,
				note: [r.alias, r.carrier, r.carrier_circuit_id].filter(Boolean).join(', ')
			}))
	);
	const nameOf = (one: string) => names[one] ?? mine[one] ?? `${what} ${one.slice(0, 8)}`;

	/**
	 * Choose one more.
	 *
	 * @param key - Its UUID.
	 */
	function add(key: string): void {
		const label = options.find((o) => o.key === key)?.label;
		if (full || !label) return;
		said = '';
		mine[key] = label;
		interfaces = [...interfaces, key];
		announce(`Added ${label}`);
	}

	/**
	 * Add the WAN circuits of a site, all of them or none.
	 *
	 * @param rows - Its circuits, in our order.
	 * @param total - How many it has.
	 * @param where - The name of the site.
	 * @returns What came of it, in words.
	 */
	function take(rows: readonly InterfaceListRow[], total: number, where: string): string {
		const fresh = rows.filter((r) => !interfaces.includes(r.ref.interface_id));
		const room = most - interfaces.length;
		if (total === 0) return `${where} has no WAN circuit.`;
		if (fresh.length === 0) return `The WAN circuits of ${where} are chosen already.`;
		if (fresh.length > room || total > rows.length)
			return (
				`${where} has ${fresh.length}${total > rows.length ? ' or more' : ''} WAN circuits to add, and there is ` +
				`room for ${room} of at most ${most}. Nothing was added. Add them one by one, or take some out.`
			);
		for (const { ref } of fresh) mine[ref.interface_id] = `${ref.device} ${ref.name}`;
		interfaces = [...interfaces, ...fresh.map((r) => r.ref.interface_id)];
		return `Added ${fresh.length} ${fresh.length === 1 ? 'circuit' : 'circuits'} of ${where}.`;
	}

	$effect(() => {
		const { data, isPlaceholderData } = wan;
		if (site === '' || !data || isPlaceholderData) return;
		const where = catalog.value.sites.find((s) => s.id === site)?.name ?? 'This site';
		site = '';
		said = untrack(() => take(data.rows, data.total, where));
	});
</script>

<div class="picker" role="group" aria-label={circuits ? 'Circuits' : 'Interfaces'}>
	<b>{circuits ? 'Circuits' : 'Interfaces'}</b>
	{#each interfaces as one (one)}
		<span class="t-badge one">
			{nameOf(one)}
			<button
				type="button"
				aria-label="Take out {nameOf(one)}"
				onclick={() => {
					said = '';
					interfaces = interfaces.filter((x) => x !== one);
					announce(`Took out ${nameOf(one)}`);
				}}
			>
				×
			</button>
		</span>
	{/each}
	<Combobox
		label="Add {circuits ? 'a circuit' : 'an interface'}"
		placeholder={full ? `${most} is the most` : 'Find by device, name, carrier or circuit ID'}
		{options}
		answered={term === '' || (found.data && !found.isPlaceholderData) ? term : null}
		none="No interface fits."
		disabled={full}
		onType={(text) => (term = text)}
		onPick={add}
	/>
	{#if circuits}
		<label for="{id}-site">
			or the WAN circuits of
			<select id="{id}-site" bind:value={site}>
				<option value="">a site</option>
				{#each catalog.value.sites as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
			</select>
		</label>
		<span role="status" data-testid="circuits-said">{said}</span>
	{/if}
</div>

<style>
	.picker {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.5rem;
		align-items: center;
		font-size: 0.87rem;
	}
	.one {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
		padding: 0.05rem 0.2rem 0.05rem 0.6rem;
	}
	.one button {
		min-width: 24px;
		min-height: 24px;
		padding: 0 0.4rem;
	}
	select {
		padding: 0.15rem 0.4rem;
	}
</style>
