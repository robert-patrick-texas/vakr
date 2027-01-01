<!--
@component
Set the state of, discover, move, or retire the selected devices on the device list (META-006,
META-009, DISC-003, E.37, E.44, E.48, ADR-040).

An operator or an admin ticks devices in the table (or every one on the page, by the
box in the table's head), and the panel shows (E.59 #11). They then give them one state: Active, Maintenance, Ping or Disabled. That is vakr's
own state, open on every device, whatever its source; a stricter state of the
source still counts. They also say how one collector polls them: On, Ping only or Off (`BulkCollector`, E.88). **Discover now** asks the collector to walk each selected
device without waiting for its schedule (E.48): a device in Ping, Disabled or Retired, or with nothing
to discover, refuses the whole request, named with its reason; a device that
already waits is not asked twice. An admin also moves them to one site (or to no site), or
retires them after one more confirmation. One change covers at most 500
devices and is all or nothing: when a move or a retirement names a device that
`inventory.toml` or hirdir manages, or any device fails its checks, nothing
changes and the refusal names the devices. A selection lasts across pages
until it is applied or cleared, and the panel names the devices of it that the
list does not show (E.55 #16). Retired sites are not offered. Requests carry
the CSRF token and are never retried. Each press leaves the keyboard on what it
brought: the question, the outcome, or the refusal (UI-011). **Check now** stands below
(`CheckNow`, E.85): it changes nothing, so the devices stay ticked.

Example: `<BulkDevices rows={page.rows} {selected} {labels} admin onClear={clear} />`
-->
<script lang="ts">
	import { some, were } from '#lib/format/counts.ts';
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import { ApiFailure } from '#lib/api/errors.ts';
	import type { BulkOut, DeviceRow, OperationBatch } from '#lib/api/types.ts';
	import CheckNow from '#lib/components/CheckNow.svelte';
	import { batchText } from '#lib/operations/words.ts';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { STATE_CHOICES, refusalOf, type SettableState } from './edit-forms.ts';
	import { sentences } from '#lib/format/sentences.ts';
	import BulkCollector from './BulkCollector.svelte';
	import SelectedAway from './SelectedAway.svelte';

	/** Devices one change may name (E.37). */
	const MAX = 500;
	/** The choice that clears the site; site UUIDs never equal it. */
	const NO_SITE = 'none';

	interface Props {
		/** The rows on this page that can be selected. */
		rows: DeviceRow[];
		/** Selected device UUIDs, from any page. */
		selected: string[];
		/** Device UUID to name, for the rows seen so far. */
		labels: Record<string, string>;
		/** Offer Move and Retire too: an admin. An operator sets the state alone (ADR-040). */
		admin: boolean;
		/** Clear the selection. */
		onClear: () => void;
	}

	const { rows, selected, labels, admin, onClear }: Props = $props();
	const client = useQueryClient();
	const options = filterOptions();
	/** Sites a device may be moved to: every one that is not retired. */
	const open = $derived(options.value.sites.filter((s) => !s.retired));
	let target = $state('');
	let chosen = $state<SettableState | ''>('');
	/** The selection that "Yes, retire" asks about; any other selection is asked about again. */
	let askedFor = $state.raw<string[] | null>(null);
	const asking = $derived(askedFor === selected);
	let outcome = $state<string | null>(null);
	let refused = $state<{ summary: string; which: string[] } | null>(null);
	const ready = $derived(selected.length > 0 && selected.length <= MAX);

	/**
	 * Say each problem of a refusal, naming the device it is about (`devices[n].field`).
	 *
	 * @param fields - Field paths to messages.
	 * @returns One line per problem.
	 */
	function named(fields: Record<string, string>): string[] {
		return Object.entries(fields).map(([key, text]) => {
			const at = /^devices\[(\d+)\](?:\.(.+))?$/.exec(key);
			if (!at) return `${key}: ${text}`;
			const name = labels[selected[Number(at[1])] ?? ''] ?? `device ${Number(at[1]) + 1}`;
			// The lists of collectors are no fields of a form, and the message says it all.
			const field = at[2]?.startsWith('collectors_') ? undefined : at[2];
			return field ? `${name}: ${field}: ${text}` : `${name}: ${text}`;
		});
	}

	/**
	 * Ask for the confirmation, or take the question back.
	 *
	 * @param on - Whether to ask.
	 */
	function ask(on: boolean): void {
		askedFor = on ? selected : null;
		void focusOn(on ? 'bulk-retire-yes' : 'bulk-retire-ask');
	}

	/** Clear the selection. That disables the button pressed, so the count takes the focus. */
	function clear(): void {
		onClear();
		void focusOn('bulk-devices-status');
	}

	/**
	 * Show what a change did, then refresh the lists and clear the selection.
	 *
	 * @param said - The outcome in words.
	 */
	function done(said: string): void {
		refused = null;
		outcome = said;
		announce(said);
		for (const key of ['devices', 'device', 'device-record', 'site-record']) {
			void client.invalidateQueries({ queryKey: [key] });
		}
		clear();
	}

	/**
	 * Say why a change was refused.
	 *
	 * @param error - What the request threw.
	 */
	function refuse(error: unknown): void {
		const r = refusalOf(error, 'selection');
		const which = named(r.fields);
		const invalid = error instanceof ApiFailure && error.kind === 'invalid' && which.length > 0;
		const summary = invalid ? 'Correct the problems below, then try again.' : r.summary;
		refused = { summary, which };
		outcome = null;
		askedFor = null;
		announce(summary);
		void focusOn('bulk-devices-refused');
	}

	const move = createMutation(() => ({
		mutationFn: () => {
			const body = { devices: selected, site: target === NO_SITE ? null : target };
			return unwrap(api.POST('/api/v1/devices/move', { body }));
		},
		onSuccess: (a: BulkOut) =>
			done(`Moved ${some(a.changed.length, 'device')}; ${were(a.unchanged.length)} there already.`),
		onError: refuse
	}));
	const setState = createMutation(() => ({
		mutationFn: (admin_state: SettableState) =>
			unwrap(api.POST('/api/v1/devices/state', { body: { devices: selected, admin_state } })),
		onSuccess: (a: BulkOut, admin_state: SettableState) => {
			const label = STATE_CHOICES.find(([value]) => value === admin_state)?.[1] ?? admin_state;
			done(
				`Set ${some(a.changed.length, 'device')} to ${label}; ${a.unchanged.length} had it already.`
			);
		},
		onError: refuse
	}));
	const discover = createMutation(() => ({
		mutationFn: () =>
			unwrap(api.POST('/api/v1/devices/rediscovery', { body: { devices: selected } })),
		onSuccess: (a: OperationBatch) => {
			done(batchText(a));
			void client.invalidateQueries({ queryKey: ['operations'] });
		},
		onError: refuse
	}));
	const retire = createMutation(() => ({
		mutationFn: () => unwrap(api.POST('/api/v1/devices/retire', { body: { devices: selected } })),
		onSuccess: (a: BulkOut) =>
			done(
				`Retired ${some(a.changed.length, 'device')}; ${were(a.unchanged.length)} retired already.`
			),
		onError: refuse
	}));
</script>

<section class="card t-panel bulk" aria-labelledby="bulk-devices-h">
	<h2 id="bulk-devices-h">Change selected devices</h2>
	<form
		class="row"
		onsubmit={(e) => {
			e.preventDefault();
			if (admin && ready && target) move.mutate();
		}}
	>
		{#if admin}
			<label>
				Move to site
				<select bind:value={target} aria-describedby="bulk-devices-note">
					<option value="" disabled>Choose a site</option>
					<option value={NO_SITE}>No site</option>
					{#each open as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
				</select>
			</label>
			<button type="submit" disabled={!ready || !target || move.isPending}>
				Move {selected.length}
			</button>
		{/if}
		<label>
			Set state
			<select bind:value={chosen} aria-describedby="bulk-devices-note">
				<option value="" disabled>Choose a state</option>
				{#each STATE_CHOICES as [value, label] (value)}<option {value}>{label}</option>{/each}
			</select>
		</label>
		<button
			type="button"
			onclick={() => chosen && setState.mutate(chosen)}
			disabled={!ready || !chosen || setState.isPending}
		>
			Set {selected.length}
		</button>
		<BulkCollector
			{selected}
			{ready}
			collectors={options.value.collectors}
			note="bulk-devices-note"
			onDone={done}
			onRefused={refuse}
		/>
		<button
			type="button"
			onclick={() => discover.mutate()}
			disabled={!ready || discover.isPending}
			data-testid="bulk-discover"
		>
			Discover now {selected.length}
		</button>
		{#if admin && asking}
			<button
				id="bulk-retire-yes"
				type="button"
				class="t-danger"
				onclick={() => retire.mutate()}
				disabled={retire.isPending}
			>
				Yes, retire {some(selected.length, 'device')}
			</button>
			<button type="button" onclick={() => ask(false)}>Keep them</button>
		{:else if admin}
			<button id="bulk-retire-ask" type="button" onclick={() => ask(true)} disabled={!ready}>
				Retire {selected.length}
			</button>
		{/if}
		<button type="button" onclick={clear} disabled={selected.length === 0}>
			Clear selection
		</button>
	</form>
	<p id="bulk-devices-note" class="muted note">
		At most {MAX} devices per change, all or nothing. Set state works on every device; a stricter state
		of the device's source still counts. Ping polls ICMP alone.
		{#if options.value.collectors.length > 1}Collector changes one collector, and the other one
			stays.{/if}
		Discover now walks each device's interfaces; Ping, Disabled and Retired devices can't be discovered.
		{#if admin}Retiring stops polling and keeps history. Devices that inventory.toml or hirdir
			manages move and retire only there.{/if}
	</p>
	<p id="bulk-devices-status" role="status" tabindex="-1" data-testid="bulk-devices-status">
		{sentences(`${selected.length} selected.`, outcome)}
	</p>
	<SelectedAway {selected} {labels} shown={rows.map((r) => r.device_id)} />
	{#if refused}
		<div id="bulk-devices-refused" class="notice t-message t-error" role="alert" tabindex="-1">
			<strong>Not changed.</strong>
			{refused.summary}
			{#if refused.which.length}<ul>
					{#each refused.which as line (line)}<li>{line}</li>{/each}
				</ul>{/if}
		</div>
	{/if}
	<CheckNow devices={selected} collectors={options.value.collectors} many />
</section>

<style>
	.note {
		font-size: 0.85rem;
		margin: 0.2rem 0;
	}
	label {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
	}
</style>
