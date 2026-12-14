<!--
@component
The add/edit device form (27.4, META-008, DB-003; admins only).

The fields are those of a `[[devices]]` table in `inventory.toml`, and the
API applies the file's rules to them; every problem it names is shown
beside its field. A new device is API-managed. A device the file manages
is shown read-only, each field saying which file manages it (META-008).
A device from hirdir has only the fields that stay vakr's own (META-020).
A change carries the version the form opened: when someone else saved in
between, the form says so and offers to reload instead of overwriting.
On a peer node the API refuses and the message names the primary
(MPOS-003). Writes carry the CSRF token and are never retried.

Example: `<DeviceForm record={null} />` (add) or `<DeviceForm {record} onReload={refetch} />`
-->
<script module lang="ts">
	import type { DeviceField as Field } from './edit-forms.ts';

	const LABELS: Record<Field, string> = {
		name: 'Name',
		address: 'Poll address',
		site: 'Site',
		credential: 'SNMP credential',
		tags: 'Tags',
		groups: 'Groups',
		admin_state: 'Admin state',
		interval: 'Poll interval',
		discovery_interval: 'Rediscovery interval',
		reachability: 'Reachability',
		address_family: 'Address family',
		comment: 'Comment'
	};
	const CHOICES: Partial<Record<Field, readonly (readonly [string, string])[]>> = {
		admin_state: [
			['enabled', 'Enabled'],
			['maintenance', 'Maintenance'],
			['disabled', 'Disabled']
		],
		reachability: [
			['', 'Default'],
			['icmp_gated', 'ICMP gated'],
			['snmp_fallback', 'SNMP fallback'],
			['icmp_only', 'ICMP only'],
			['snmp_only', 'SNMP only']
		],
		address_family: [
			['', 'Either'],
			['ipv4', 'IPv4'],
			['ipv6', 'IPv6']
		]
	};
</script>

<script lang="ts">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { tick } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { DeviceRecordOut } from '#lib/api/types.ts';
	import { deviceHref } from '#lib/links.ts';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { showSaved } from '#lib/query/records.ts';
	import {
		DEVICE_FIELDS,
		deviceDraft,
		emptyDevice,
		refusalOf,
		toDeviceCreate,
		toDevicePatch,
		type DeviceField,
		type Refusal
	} from './edit-forms.ts';
	import DecidedThere from './DecidedThere.svelte';
	import FormField from './FormField.svelte';

	interface Props {
		/** The stored device, or null to add one. */
		record: DeviceRecordOut | null;
		/** Read the stored device again after a conflict. */
		onReload?: () => void;
		/** The stored record after a save; the page shows it and opens the new version. */
		onSaved: (answer: DeviceRecordOut) => void;
	}

	const { record, onReload, onSaved }: Props = $props();
	// `OpenedForm` makes the form anew for each version it opens, so these are fixed.
	// svelte-ignore state_referenced_locally
	const current = record;
	const before = current ? deviceDraft(current) : emptyDevice();
	const draft = $state({ ...before });
	let refusal = $state<Refusal | null>(null);
	let summary: HTMLElement | null = $state(null);
	const options = filterOptions();
	const client = useQueryClient();
	const editable = current?.editable ?? true;
	const owner = current && !current.editable ? current.managed_by_source : null;
	const closed = DEVICE_FIELDS.filter((f) => current?.closed_fields.includes(f));
	const open = DEVICE_FIELDS.filter((f) => !closed.includes(f));
	/** hirdir's state, when it is the stricter one and so the one that counts (META-021). */
	const stops = current && current.admin_state !== current.own_admin_state;
	const NOTES: Record<DeviceField, string> = {
		name: 'Unique, retired devices included.',
		address: 'IP address or DNS name to poll; not one another device polls.',
		site: 'An existing site. The Sites page lists them.',
		credential: 'The SNMP credential’s name in the credentials file, never the community.',
		tags: 'Comma-separated; missing tags are created.',
		groups: 'Comma-separated; missing groups are created.',
		admin_state: stops
			? `vakr’s own state. hirdir’s is ${current.admin_state}, and the stricter one counts.`
			: closed.length
				? 'vakr’s own state. hirdir can stop the device too.'
				: 'Retire a device with “Retire device”.',
		interval: 'Poll interval override, such as 120s (30s to 1h); blank for the default.',
		discovery_interval: 'Rediscovery override, such as 24h (30s to 30d).',
		reachability: 'How ICMP gates SNMP; blank for the default.',
		address_family: 'For a DNS name with both families.',
		comment: 'Up to 4,096 characters.'
	};

	/**
	 * The problem or ownership note of a field.
	 *
	 * @param field - The field.
	 * @returns The message, or `null`.
	 */
	function problem(field: DeviceField): string | null {
		return refusal?.fields[field] ?? (owner ? `Managed by ${owner}.` : null);
	}

	const save = createMutation(() => ({
		mutationFn: async () => {
			if (current === null) {
				return unwrap(api.POST('/api/v1/devices', { body: toDeviceCreate(draft) }));
			}
			const path = { params: { path: { device_uuid: current.id } } };
			const body = toDevicePatch(draft, before, current.version);
			return unwrap(api.PATCH('/api/v1/devices/{device_uuid}', { ...path, body }));
		},
		onSuccess: async (answer: DeviceRecordOut) => {
			refusal = null;
			if (current) await showSaved(client, 'device-record', answer);
			for (const key of ['devices', 'device', 'device-interfaces']) {
				void client.invalidateQueries({ queryKey: [key] });
			}
			announce(answer.changes.length ? `Saved ${answer.name}.` : 'Nothing to change.');
			onSaved(answer);
		},
		onError: async (error: unknown) => {
			refusal = refusalOf(error, 'device');
			// The site may have been retired since the choices were read.
			if (refusal.fields['site']) void client.invalidateQueries({ queryKey: ['catalog', 'sites'] });
			announce(`Not saved. ${refusal.summary}`);
			await tick();
			summary?.focus();
		}
	}));
</script>

<form
	class="inventory-form"
	aria-label={current ? `Edit ${current.name}` : 'Add a device'}
	onsubmit={(e) => {
		e.preventDefault();
		save.mutate();
	}}
>
	{#if owner}
		<p class="notice notice-amber" data-testid="managed-by-file">
			Managed by {owner}: change it there and run <code>vakr inventory apply</code> (META-008).
		</p>
	{/if}
	<DecidedThere
		labels={closed.map((f) => LABELS[f])}
		kind={current?.form ?? 'single'}
		hid={current?.hid}
	/>
	<fieldset disabled={!editable}>
		<legend class="sr-only">Device fields</legend>
		<div class="grid">
			{#each open as field (field)}
				{@const choices = CHOICES[field]}
				<FormField
					id="dev-{field}"
					label={LABELS[field]}
					note={NOTES[field]}
					problem={problem(field)}
				>
					{#if field === 'comment'}
						<textarea
							id="dev-comment"
							rows="2"
							maxlength="4096"
							aria-describedby="dev-comment-note"
							bind:value={draft.comment}></textarea>
					{:else if field === 'site' || choices}
						<select
							id="dev-{field}"
							aria-describedby="dev-{field}-note"
							aria-invalid={refusal?.fields[field] ? 'true' : undefined}
							bind:value={draft[field]}
						>
							{#if field === 'site'}
								<option value="">No site</option>
								{#each options.value.sites.filter((s) => !s.retired) as s (s.id)}<option
										value={s.id}
									>
										{s.name}
									</option>{/each}
							{/if}
							{#each choices ?? [] as [value, text] (value)}<option {value}>{text}</option>{/each}
							{#if field === 'admin_state' && before.admin_state === 'retired'}
								<option value="retired">Retired</option>
							{/if}
						</select>
					{:else}
						<input
							id="dev-{field}"
							required={field === 'name' || field === 'address'}
							maxlength={field === 'tags' || field === 'groups' ? 4096 : 255}
							autocomplete="off"
							aria-describedby="dev-{field}-note"
							aria-invalid={refusal?.fields[field] ? 'true' : undefined}
							bind:value={draft[field]}
						/>
					{/if}
				</FormField>
			{/each}
		</div>
	</fieldset>
	{#if refusal}
		<div class="notice notice-red" role="alert" tabindex="-1" bind:this={summary}>
			<strong>Not saved.</strong>
			{refusal.summary}
			{#if refusal.conflict && onReload}
				<button type="button" onclick={onReload}>Reload the device</button>
			{/if}
		</div>
	{/if}
	<div class="row">
		{#if editable}<button type="submit" disabled={save.isPending}>
				{current ? 'Save changes' : 'Add device'}
			</button>{/if}
		<a href={current ? deviceHref(current.id) : '/devices'}>
			{current ? 'Back to the device' : 'Cancel'}
		</a>
	</div>
</form>
