<!--
@component
"Retire device" with a confirmation step: the soft delete (META-009; admins only).

Retiring stops polling within seconds; the device's graphs, interfaces,
and identity history stay, and setting the admin state back to Active
restores it. The first button only asks; the second, which names the
device, sends `DELETE` with the version the page shows (DB-003). A
refusal (a file manages the device, a peer node, a newer version) is said
in words and announced. Each press leaves the keyboard on what it brought,
as `RetirePlace` does (UI-011). When a device from hirdir ends is for hirdir to say, so
there is no button for one, but a link (META-020).

Example: `<RetireDevice record={record} />`
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { DeviceRecordOut } from '#lib/api/types.ts';
	import { deviceHref } from '#lib/links.ts';
	import { refusalOf, type Refusal } from './edit-forms.ts';
	import { inventorySource } from './source.ts';
	import SourceLink from './SourceLink.svelte';

	interface Props {
		record: DeviceRecordOut;
		/** Read the stored record again after a conflict. */
		onReload: () => void;
	}

	const { record, onReload }: Props = $props();
	const client = useQueryClient();
	let asking = $state(false);
	let refused = $state<Refusal | null>(null);

	/**
	 * Ask for the confirmation, or take the question back.
	 *
	 * @param on - Whether to ask.
	 */
	function ask(on: boolean): void {
		asking = on;
		void focusOn(on ? 'retire-yes' : 'retire-ask');
	}

	const retire = createMutation(() => ({
		mutationFn: () =>
			unwrap(
				api.DELETE('/api/v1/devices/{device_uuid}', {
					params: { path: { device_uuid: record.id }, query: { version: record.version } }
				})
			),
		onSuccess: async (answer: DeviceRecordOut) => {
			for (const key of ['devices', 'device', 'device-record']) {
				void client.invalidateQueries({ queryKey: [key] });
			}
			announce(`Retired ${answer.name}.`);
			await goto(deviceHref(answer.id));
			await focusOn('main');
		},
		onError: (error: unknown) => {
			refused = refusalOf(error, 'device');
			announce(`Not saved. ${refused.summary}`);
			void focusOn('retire-refused');
		}
	}));
</script>

<section class="card t-panel" aria-labelledby="retire-h">
	<h2 id="retire-h">Retire</h2>
	{#if record.closed_fields.includes('retired')}
		<p data-testid="retired-by-source">
			{#if !inventorySource()}
				vakr doesn’t follow hirdir any more. Run <code>vakr inventory adopt</code>, and you can
				retire or restore the device here.
			{:else if record.admin_state === 'retired'}
				hirdir ended this device. It comes back when it is in use there.
			{:else}
				hirdir decides when this device ends: clear vakr’s box on it there, or retire it there. To
				stop polling it at once, set its admin state to Disabled above.
			{/if}
			<SourceLink kind={record.form ?? 'single'} hid={record.hid}>Open it in hirdir</SourceLink>
		</p>
	{:else if record.admin_state === 'retired'}
		<p>This device is retired. Set its admin state to Active above to restore it.</p>
	{:else}
		<p>
			Retiring stops polling. The device’s history, interfaces, and identity history stay, and you
			can restore it later.
		</p>
		{#if asking}
			<button
				id="retire-yes"
				type="button"
				class="t-danger"
				onclick={() => retire.mutate()}
				disabled={retire.isPending}
			>
				Yes, retire {record.name}
			</button>
			<button type="button" onclick={() => ask(false)}>Keep it</button>
		{:else}
			<button id="retire-ask" type="button" onclick={() => ask(true)} disabled={!record.editable}>
				Retire device
			</button>
		{/if}
	{/if}
	{#if refused}
		<div id="retire-refused" class="notice t-message t-error" role="alert" tabindex="-1">
			<strong>Not saved.</strong>
			{refused.summary}
			{#if refused.conflict}
				<button type="button" onclick={onReload}>Reload the device</button>
			{/if}
		</div>
	{/if}
</section>
