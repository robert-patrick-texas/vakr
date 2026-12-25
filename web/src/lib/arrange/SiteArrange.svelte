<!--
@component
Our order of a site's devices, arranged by hand, with a star for a key device (UI-005, SEC-018, DB-003;
Appendix E.60 #20 to #22, E.62 #15 to #17).

There is one order for everybody. A key device stands above the others, and a device moves among those of
its own mark. One request changes everything or nothing, and names the numbers and the marks that the page
showed.

Example: `<SiteArrange {site} rows={devices.rows} />`
-->
<script lang="ts">
	import { useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { DeviceRow, SiteOut } from '#lib/api/types.ts';
	import { kindOf, sorted } from '#lib/sites/groups.ts';
	import Arrange from './Arrange.svelte';
	import type { ArrangeRow, OrderSave } from './parts.ts';
	import { orderRefusal } from './refusal.ts';

	/** Devices in one change (E.60 #21). */
	const MOST = 600;
	const KEY = 'Key devices';

	interface Props {
		site: SiteOut;
		rows: DeviceRow[];
	}

	const { site, rows }: Props = $props();
	const client = useQueryClient();
	const list = $derived(
		sorted(rows, 'ours').map((r): ArrangeRow => ({
			id: r.device_id,
			name: r.name,
			band: r.key_device ? KEY : 'Other devices',
			number: r.place ?? null,
			about: `${kindOf(r).replaceAll('-', ' ')}, ${r.address}`
		}))
	);
	/**
	 * The devices that had a star when the page showed them.
	 *
	 * @param change - The change, with the rows that it rests on.
	 * @param ids - The devices asked about, as the keys of an object.
	 * @returns Their UUIDs.
	 */
	const starred = (change: OrderSave, ids: object): string[] =>
		change.rows.filter((r) => r.band === KEY && r.id in ids).map((r) => r.id);
	let refused = $state<string | null>(null);

	/** Read every list that shows the order again. */
	const reread = () =>
		Promise.all(
			['devices', 'site-summaries', 'latency'].map((key) =>
				client.invalidateQueries({ queryKey: [key] })
			)
		);

	/**
	 * Send numbers and marks, and read the order again, also after a refusal.
	 *
	 * @param change - The numbers, and those that the page showed.
	 * @param key - The devices that have the mark afterwards, among those that change.
	 */
	async function send(change: OrderSave, key: string[]): Promise<void> {
		try {
			await unwrap(
				api.POST('/api/v1/sites/{site_uuid}/devices/order', {
					params: { path: { site_uuid: site.id } },
					body: {
						devices: change.numbers,
						key,
						seen: change.seen,
						seen_key: starred(change, change.seen)
					}
				})
			);
		} finally {
			await reread();
		}
	}

	/**
	 * Mark a device as a key device, or take the mark away. Its number stays.
	 *
	 * @param row - The device.
	 */
	async function star(row: ArrangeRow): Promise<void> {
		const on = row.band !== KEY;
		const numbers = { [row.id]: row.number };
		refused = null;
		try {
			await send({ numbers, seen: numbers, rows: [row] }, on ? [row.id] : []);
			announce(`${row.name} is ${on ? 'a key device now' : 'no key device any more'}.`);
		} catch (error) {
			refused = orderRefusal(error, () => row.name);
			announce(`Not saved. ${refused}`);
		}
	}
</script>

{#if refused}
	<div class="notice t-message t-error" role="alert"><strong>Not saved.</strong> {refused}</div>
{/if}
<Arrange
	caption="Order of the devices of {site.name}"
	rows={list}
	most={MOST}
	save={(change) => send(change, starred(change, change.numbers))}
>
	{#snippet mark(row)}
		<button
			type="button"
			class="star"
			aria-pressed={row.band === KEY}
			aria-label="Key device: {row.name}"
			onclick={() => void star(row)}
		>
			<span aria-hidden="true">{row.band === KEY ? '★' : '☆'}</span> Key
		</button>
	{/snippet}
</Arrange>

<style>
	.star {
		min-height: 1.7rem;
		padding: 0 0.6rem;
	}
</style>
