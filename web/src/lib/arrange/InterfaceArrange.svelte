<!--
@component
The order of a device's interfaces, arranged by hand (LIFE-007, UI-006, DB-003, WEB-T08; Appendix E.49
#12, E.56 #18, E.62 #15 to #17).

A number orders an interface inside its tier alone, after the sticky ones and the WAN circuits. So each of
those is a group of its own here, and a row moves inside its group. One request changes everything or
nothing, and names the numbers that the page showed. An interface that `inventory.toml` governs refuses the
change with that reason.

Example: `<InterfaceArrange {deviceId} />`
-->
<script lang="ts">
	import { createQuery, useQueryClient } from '@tanstack/svelte-query';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { aboutInterface } from '#lib/format/interfaces.ts';
	import { TIERS, type Tier } from '#lib/format/tiers.ts';
	import { orderedInterfacesQuery } from '#lib/query/reads-sites.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import Arrange from './Arrange.svelte';
	import type { ArrangeRow, OrderSave } from './arranger.svelte.ts';

	/** Interfaces in one change (E.49 #12). */
	const MOST = 1000;

	interface Props {
		deviceId: string;
	}

	const { deviceId }: Props = $props();
	const client = useQueryClient();
	const query = createQuery(() => orderedInterfacesQuery(deviceId));
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) => d.rows.length === 0,
			partial: (d) => (d.cut ? [`Only the first ${d.rows.length} interfaces are here.`] : [])
		})
	);

	/**
	 * The group in which a number orders an interface (E.42 #4).
	 *
	 * @param row - The interface.
	 * @returns Such as `Primary, sticky`.
	 */
	function bandOf(row: InterfaceListRow): string {
		const { ref } = row;
		const tier = ref.markers.find((m): m is Tier => m in TIERS) ?? 'secondary';
		const groups = [
			ref.markers.includes('sticky') && 'sticky',
			ref.markers.includes('WAN') && 'WAN circuits'
		];
		return [TIERS[tier], ...groups].filter(Boolean).join(', ');
	}

	const listed = (rows: InterfaceListRow[]) =>
		rows.map((r): ArrangeRow => ({
			id: r.ref.interface_id,
			name: r.ref.name,
			band: bandOf(r),
			number: r.display_rank ?? null,
			about: aboutInterface(r.ref) || '—'
		}));

	/**
	 * Send numbers, and read the order again, also after a refusal.
	 *
	 * @param change - The numbers, and those that the page showed.
	 */
	async function save(change: OrderSave): Promise<void> {
		try {
			await unwrap(
				api.POST('/api/v1/devices/{device_uuid}/interfaces/order', {
					params: { path: { device_uuid: deviceId } },
					body: { interfaces: change.numbers, seen: change.seen }
				})
			);
		} finally {
			await client.invalidateQueries({ queryKey: ['device-interfaces', deviceId] });
			void client.invalidateQueries({ queryKey: ['interfaces'] });
		}
	}
</script>

<PageStatus state={shown} label="Order" emptyText="This device has no interface to arrange.">
	{#snippet children(d)}
		<Arrange caption="Order of the interfaces" rows={listed(d.rows)} most={MOST} {save} />
	{/snippet}
</PageStatus>
