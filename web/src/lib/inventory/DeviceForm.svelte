<!--
@component
The add/edit device form (27.4, META-008, DB-003; admins, and operators for the notes).

The fields are those of a `[[devices]]` table in `inventory.toml`, and the
API applies the file's rules to them; every problem it names is shown
beside its field. A new device is API-managed. A device the file manages
is shown read-only, each field saying which file manages it (META-008).
A device from hirdir has only the fields that stay vakr's own (META-020).
A change carries the version the form opened: when someone else saved in
between, the form says so and offers to reload instead of overwriting.
On a peer node the API refuses and the message names the primary
(MPOS-003). Writes carry the CSRF token and are never retried. With
`notesOnly` it has the tags and the comment alone, for an operator (E.58 #17).

Example: `<DeviceForm record={null} />` (add) or `<DeviceForm {record} onReload={refetch} />`
-->
<script lang="ts">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { tick } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { DeviceRecordOut } from '#lib/api/types.ts';
	import { deviceHref } from '#lib/links.ts';
	import { showSaved } from '#lib/query/records.ts';
	import { changed, guardUnsaved } from '#lib/state/unsaved.ts';
	import {
		DEVICE_FIELDS,
		deviceDraft,
		emptyDevice,
		refusalOf,
		toDeviceCreate,
		toDevicePatch,
		type Refusal
	} from './edit-forms.ts';
	import DecidedThere from './DecidedThere.svelte';
	import DeviceFields, { LABELS } from './DeviceFields.svelte';

	interface Props {
		/** The stored device, or null to add one. */
		record: DeviceRecordOut | null;
		/** The comment and the tags alone: all that the API takes from an operator (E.56 #15). */
		notesOnly?: boolean;
		/** Read the stored device again after a conflict. */
		onReload?: () => void;
		/** The stored record after a save; the page shows it and opens the new version. */
		onSaved: (answer: DeviceRecordOut) => void;
	}

	const { record, notesOnly = false, onReload, onSaved }: Props = $props();
	// `OpenedForm` makes the form anew for each version it opens, so these are fixed.
	// svelte-ignore state_referenced_locally
	const current = record;
	const before = current ? deviceDraft(current) : emptyDevice();
	let draft = $state({ ...before });
	if (current) {
		// After a retirement the page goes to the device by itself, and there is nothing to save.
		const retired = deviceHref(current.id);
		guardUnsaved(
			() => changed(draft, before),
			(going) => going.type === 'goto' && going.to?.url.pathname === retired
		);
	}
	let refusal = $state<Refusal | null>(null);
	let summary: HTMLElement | null = $state(null);
	const client = useQueryClient();
	const editable = current?.editable ?? true;
	const owner = current && !current.editable ? current.managed_by_source : null;
	const closed = DEVICE_FIELDS.filter((f) => current?.closed_fields.includes(f));
	// A person's role doesn't change while the form is open.
	const open = DEVICE_FIELDS.filter(
		(f) => !closed.includes(f) && (!notesOnly || f === 'tags' || f === 'comment')
	);
	/** hirdir's state, when it is the stricter one and so the one that counts (META-021). */
	const stops = current && current.admin_state !== current.own_admin_state;
	const notes = {
		admin_state: stops
			? `vakr’s own state. hirdir’s is ${current.admin_state}, and the stricter one counts.`
			: closed.length
				? 'vakr’s own state. hirdir can stop the device too.'
				: undefined
	};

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
		<p class="notice t-message t-attention" data-testid="managed-by-file">
			Managed by {owner}: change it there and run <code>vakr inventory apply</code> (META-008).
		</p>
	{/if}
	<DecidedThere
		labels={notesOnly ? [] : closed.map((f) => LABELS[f])}
		kind={current?.form ?? 'single'}
		hid={current?.hid}
	/>
	<fieldset disabled={!editable}>
		<legend class="sr-only">Device fields</legend>
		<div class="grid">
			<DeviceFields
				fields={open}
				bind:draft
				problems={refusal?.fields ?? {}}
				{notes}
				{owner}
				retired={before.admin_state === 'retired'}
			/>
		</div>
	</fieldset>
	{#if refusal}
		<div class="notice t-message t-error" role="alert" tabindex="-1" bind:this={summary}>
			<strong>Not saved.</strong>
			{refusal.summary}
			{#if refusal.conflict && onReload}
				<button type="button" onclick={onReload}>Reload the device</button>
			{/if}
		</div>
	{/if}
	<div class="row">
		{#if editable}<button type="submit" class="t-primary" disabled={save.isPending}>
				{current ? 'Save changes' : 'Add device'}
			</button>{/if}
		<a href={current ? deviceHref(current.id) : '/devices'}>
			{current ? 'Back to the device' : 'Cancel'}
		</a>
	</div>
</form>
