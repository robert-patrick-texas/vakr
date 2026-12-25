<!--
@component
A device's state on its page: vakr's own, the source's, and what counts (7.5, META-026, ADR-040).

vakr's own state is a running status that an operator or an admin sets here,
on any device, whatever its source: Active, Maintenance, Ping or Disabled,
through the same request as the device list's Set state. The state that
`inventory.toml` or hirdir gives is a second layer. The most restrictive
polling of the two counts, and the Maintenance mark holds if either says so,
so a person can't make a device less strict than its source: that change
belongs at the source. A viewer and a kiosk display see the state only. An
admin takes up a retired device on the edit page. The box opens under the
device's name, from its button there (E.58 #8). A state that is chosen and not saved asks before the
page is left (E.63 #30).

Example: `<DeviceState deviceId={id} />`
-->
<script lang="ts">
	import { createMutation, createQuery, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { BulkOut, DeviceRecordOut } from '#lib/api/types.ts';
	import { canSetState } from '#lib/api/session.svelte.ts';
	import { deviceRecordQuery } from '#lib/query/reads-inventory.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { ADMIN_STATE_LABELS } from '#lib/state/filters.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { guardUnsaved } from '#lib/state/unsaved.ts';
	import { STATE_CHOICES, refusalOf, type SettableState } from './edit-forms.ts';

	interface Props {
		/** The device's UUID. */
		deviceId: string;
	}

	const { deviceId }: Props = $props();
	const client = useQueryClient();
	const record = createQuery(() => deviceRecordQuery(deviceId));
	let chosen = $state<SettableState | ''>('');
	/** The last state that vakr took from here: it is no longer unsaved. */
	let taken = $state<SettableState | ''>('');
	guardUnsaved(() => chosen !== '' && chosen !== taken && chosen !== record.data?.own_admin_state);
	let outcome = $state<string | null>(null);
	let refused = $state<string | null>(null);

	/**
	 * Name the device's source in words: `inventory.toml` or `hirdir`.
	 *
	 * @param r - The record.
	 * @returns The source's name.
	 */
	function sourceName(r: DeviceRecordOut): string {
		return r.managed_by_source.replace(/^source:/, '');
	}

	/**
	 * Say what counts: the state, its Maintenance mark, and the source when it decides.
	 *
	 * @param r - The record.
	 * @returns Such as "Disabled (by hirdir)" or "Ping, Maintenance".
	 */
	function inForce(r: DeviceRecordOut): string {
		const mark = r.maintenance && r.admin_state !== 'maintenance' ? ', Maintenance' : '';
		const by = r.admin_state !== r.own_admin_state ? ` (by ${sourceName(r)})` : '';
		return `${ADMIN_STATE_LABELS[r.admin_state]}${mark}${by}`;
	}

	const setState = createMutation(() => ({
		mutationFn: (admin_state: SettableState) =>
			unwrap(api.POST('/api/v1/devices/state', { body: { devices: [deviceId], admin_state } })),
		onSuccess: (a: BulkOut, admin_state: SettableState) => {
			refused = null;
			taken = admin_state;
			const label = ADMIN_STATE_LABELS[admin_state];
			outcome = a.changed.length ? `Set to ${label}.` : `It was ${label} already.`;
			announce(outcome);
			for (const key of ['devices', 'device', 'device-record']) {
				void client.invalidateQueries({ queryKey: [key] });
			}
			void focusOn('device-state-status');
		},
		onError: (error: unknown) => {
			const r = refusalOf(error, 'device');
			refused = [r.summary, ...Object.values(r.fields)].join(' ');
			outcome = null;
			announce(`Not saved. ${refused}`);
			void focusOn('device-state-refused');
		}
	}));
</script>

<section class="card t-panel box" aria-labelledby="device-state-h">
	<h2 id="device-state-h">State</h2>
	<PageStatus state={pageState(record)} label="State">
		{#snippet children(r)}
			<dl class="facts">
				<dt>Counts</dt>
				<dd data-testid="state-in-force">{inForce(r)}</dd>
				<dt>vakr</dt>
				<dd data-testid="state-own">{ADMIN_STATE_LABELS[r.own_admin_state]}</dd>
				{#if r.source_admin_state}
					<dt>{sourceName(r)}</dt>
					<dd data-testid="state-source">{ADMIN_STATE_LABELS[r.source_admin_state]}</dd>
				{/if}
			</dl>
			{#if canSetState() && r.admin_state !== 'retired'}
				<form
					class="row"
					onsubmit={(e) => {
						e.preventDefault();
						if (chosen) setState.mutate(chosen);
					}}
				>
					<label>
						vakr state
						<select bind:value={chosen} aria-describedby="device-state-note">
							<option value="" disabled>Choose a state</option>
							{#each STATE_CHOICES as [value, label] (value)}<option {value}>{label}</option>{/each}
						</select>
					</label>
					<button type="submit" disabled={!chosen || setState.isPending}>Save state</button>
				</form>
				<p id="device-state-note" class="muted note">
					The stricter of the two counts. Ping polls ICMP alone.
				</p>
			{/if}
			<p id="device-state-status" role="status" tabindex="-1">{outcome ?? ''}</p>
			{#if refused}
				<div id="device-state-refused" class="notice t-message t-error" role="alert" tabindex="-1">
					<strong>Not saved.</strong>
					{refused}
				</div>
			{/if}
		{/snippet}
	</PageStatus>
</section>

<style>
	.box {
		margin: 0.4rem 0;
	}
	.box h2 {
		margin-top: 0;
	}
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
