<!--
@component
Move, set the state of, or retire the selected devices on the device list (META-006, META-009,
E.37, E.44; admins only).

The admin ticks devices in the table (or every one on the page), then
moves them to one site (or to no site), gives them one state (Active,
Maintenance, Ping or Disabled), or retires them after one more
confirmation. One change covers at most 500 devices and is all or
nothing: when `inventory.toml` manages any selected device, or any device
fails its checks, nothing changes and the refusal names the devices. A
selection lasts across pages until it is applied or cleared. Retired sites
are not offered, and a device from hirdir can't be selected (META-020): the
page gives only the rows that can. Requests carry the CSRF token and are never retried. Each
press leaves the keyboard on what it brought: the question, the outcome, or the refusal (UI-011).

Example: `<BulkDevices rows={page.rows} {selected} {labels} onSelectPage={all} onClear={clear} />`
-->
<script lang="ts">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import { ApiFailure } from '#lib/api/errors.ts';
	import type { BulkOut, DeviceRow } from '#lib/api/types.ts';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { STATE_CHOICES, refusalOf, type SettableState } from './edit-forms.ts';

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
		/** Select or clear every row on this page. */
		onSelectPage: (on: boolean) => void;
		/** Clear the selection. */
		onClear: () => void;
	}

	const { rows, selected, labels, onSelectPage, onClear }: Props = $props();
	const client = useQueryClient();
	const options = filterOptions();
	/** Sites a device may be moved to: every one that is not retired. */
	const open = $derived(options.value.sites.filter((s) => !s.retired));
	let target = $state('');
	let chosen = $state<SettableState | ''>('');
	let asking = $state(false);
	let outcome = $state<string | null>(null);
	let refused = $state<{ summary: string; which: string[] } | null>(null);
	const allOnPage = $derived(rows.length > 0 && rows.every((r) => selected.includes(r.device_id)));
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
			return at[2] ? `${name}: ${at[2]}: ${text}` : `${name}: ${text}`;
		});
	}

	/**
	 * Ask for the confirmation, or take the question back.
	 *
	 * @param on - Whether to ask.
	 */
	function ask(on: boolean): void {
		asking = on;
		void focusOn(on ? 'bulk-retire-yes' : 'bulk-retire-ask');
	}

	/**
	 * Show what a change did, then refresh the lists and clear the selection.
	 *
	 * @param said - The outcome in words.
	 */
	function done(said: string): void {
		refused = null;
		asking = false;
		outcome = said;
		announce(said);
		for (const key of ['devices', 'device', 'device-record', 'site-record']) {
			void client.invalidateQueries({ queryKey: [key] });
		}
		onClear();
		void focusOn('bulk-devices-status');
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
		asking = false;
		announce(summary);
		void focusOn('bulk-devices-refused');
	}

	const move = createMutation(() => ({
		mutationFn: () => {
			const body = { devices: selected, site: target === NO_SITE ? null : target };
			return unwrap(api.POST('/api/v1/devices/move', { body }));
		},
		onSuccess: (a: BulkOut) =>
			done(`Moved ${a.changed.length} device(s); ${a.unchanged.length} were there already.`),
		onError: refuse
	}));
	const setState = createMutation(() => ({
		mutationFn: (admin_state: SettableState) =>
			unwrap(api.POST('/api/v1/devices/state', { body: { devices: selected, admin_state } })),
		onSuccess: (a: BulkOut, admin_state: SettableState) => {
			const label = STATE_CHOICES.find(([value]) => value === admin_state)?.[1] ?? admin_state;
			done(`Set ${a.changed.length} device(s) to ${label}; ${a.unchanged.length} had it already.`);
		},
		onError: refuse
	}));
	const retire = createMutation(() => ({
		mutationFn: () => unwrap(api.POST('/api/v1/devices/retire', { body: { devices: selected } })),
		onSuccess: (a: BulkOut) =>
			done(`Retired ${a.changed.length} device(s); ${a.unchanged.length} were retired already.`),
		onError: refuse
	}));
</script>

<section class="card bulk" aria-labelledby="bulk-devices-h">
	<h2 id="bulk-devices-h">Change selected devices</h2>
	<form
		class="row"
		onsubmit={(e) => {
			e.preventDefault();
			if (ready && target) move.mutate();
		}}
	>
		<label>
			<input
				type="checkbox"
				checked={allOnPage}
				disabled={rows.length === 0}
				onchange={(e) => onSelectPage(e.currentTarget.checked)}
			/>
			Select all {rows.length} on this page
		</label>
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
		{#if asking}
			<button
				id="bulk-retire-yes"
				type="button"
				onclick={() => retire.mutate()}
				disabled={retire.isPending}
			>
				Yes, retire {selected.length} device(s)
			</button>
			<button type="button" onclick={() => ask(false)}>Keep them</button>
		{:else}
			<button id="bulk-retire-ask" type="button" onclick={() => ask(true)} disabled={!ready}>
				Retire {selected.length}
			</button>
		{/if}
		<button type="button" onclick={onClear} disabled={selected.length === 0}>
			Clear selection
		</button>
	</form>
	<p id="bulk-devices-note" class="muted note">
		At most {MAX} devices per change, all or nothing. Ping polls ICMP alone. Retiring stops polling and
		keeps history. Devices that inventory.toml manages change only in the file, and devices from hirdir
		only there.
	</p>
	<p id="bulk-devices-status" role="status" tabindex="-1" data-testid="bulk-devices-status">
		{selected.length} selected.{#if outcome}
			{outcome}{/if}
	</p>
	{#if refused}
		<div id="bulk-devices-refused" class="notice notice-red" role="alert" tabindex="-1">
			<strong>Not changed.</strong>
			{refused.summary}
			{#if refused.which.length}<ul>
					{#each refused.which as line (line)}<li>{line}</li>{/each}
				</ul>{/if}
		</div>
	{/if}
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
