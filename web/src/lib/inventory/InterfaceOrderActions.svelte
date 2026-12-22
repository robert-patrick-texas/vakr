<!--
@component
Save the numbers typed in a device's interface tables, in one change (LIFE-007, E.49 #12, #14).

An operator or an admin types a number from 0 to 1,000,000 in the Order box of any interface, or
empties it to clear the number. A lower number comes first inside the interface's tier, after
sticky and WAN circuits. **Save order** sends every number that changed, in one request, all or
nothing; a box that is not a whole number in range is named, and nothing is sent. When
`inventory.toml` governs an interface, nothing changes and the notice names it. The request
carries the CSRF token and is never retried. Each press leaves the keyboard on what it brought:
the outcome, the refusal, or the count (UI-011, E.55 #21).

Example: `<InterfaceOrderActions {deviceId} {numbers} {stored} {labels} onDone={clear} />`
-->
<script lang="ts">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import { ApiFailure } from '#lib/api/errors.ts';
	import type { TagChangeOut } from '#lib/api/types.ts';
	import { refusalOf } from '#lib/inventory/edit-forms.ts';
	import { ORDER_RANGE, orderChange } from '#lib/inventory/order.ts';
	import { sentences } from '#lib/format/sentences.ts';

	interface Props {
		deviceId: string;
		/** Interface UUID to what its Order box holds, for each box changed. */
		numbers: Record<string, string>;
		/** Interface UUID to its stored number, for the same interfaces. */
		stored: Record<string, number | null>;
		/** Interface UUID to its name, for the rows seen so far. */
		labels: Record<string, string>;
		/** Forget what was typed. */
		onDone: () => void;
	}

	const { deviceId, numbers, stored, labels, onDone }: Props = $props();
	const client = useQueryClient();
	const change = $derived(orderChange(numbers, stored));
	const count = $derived(Object.keys(change.body).length);
	const nameOf = (id: string) => labels[id] ?? 'an interface';
	let outcome = $state<string | null>(null);
	let refused = $state<{ summary: string; which: string[] } | null>(null);
	let sent: string[] = [];

	/** Forget what was typed. That disables the button pressed, so the count takes the focus. */
	function clear(): void {
		onDone();
		void focusOn('order-status');
	}

	const save = createMutation(() => ({
		mutationFn: () => {
			sent = Object.keys(change.body);
			return unwrap(
				api.POST('/api/v1/devices/{device_uuid}/interfaces/order', {
					params: { path: { device_uuid: deviceId } },
					body: { interfaces: change.body }
				})
			);
		},
		onSuccess: (answer: TagChangeOut) => {
			refused = null;
			outcome = `Saved ${answer.changed.length}.`;
			announce(outcome);
			for (const key of ['device-interfaces', 'interfaces']) {
				void client.invalidateQueries({ queryKey: [key] });
			}
			clear();
		},
		onError: (error: unknown) => {
			const r = refusalOf(error, 'order');
			const which = Object.keys(r.fields)
				.filter((key) => /^interfaces\[\d+\]$/.test(key))
				.map((key) => nameOf(sent[Number(key.slice('interfaces['.length, -1))] ?? ''));
			const forbidden = error instanceof ApiFailure && error.kind === 'forbidden';
			const summary = forbidden ? "Your role can't change the order." : r.summary;
			refused = { summary, which };
			outcome = null;
			announce(summary);
			void focusOn('order-refused');
		}
	}));
</script>

<section class="card t-panel order" aria-labelledby="order-h">
	<h3 id="order-h">Order</h3>
	<p id="order-note" class="muted note">
		Type a number in the Order box: {ORDER_RANGE.min} to {ORDER_RANGE.max.toLocaleString('en')},
		lower first inside the tier, after sticky and WAN circuits. Empty clears it.
	</p>
	<form
		class="row"
		onsubmit={(e) => {
			e.preventDefault();
			if (count > 0 && change.invalid.length === 0) save.mutate();
		}}
	>
		<button
			type="submit"
			aria-describedby="order-note"
			disabled={count === 0 || change.invalid.length > 0 || save.isPending}
		>
			Save order
		</button>
		<button type="button" onclick={clear} disabled={Object.keys(numbers).length === 0}>
			Undo changes
		</button>
	</form>
	<p id="order-status" role="status" tabindex="-1" data-testid="order-status">
		{sentences(`${count} changed.`, outcome)}
	</p>
	{#if change.invalid.length}
		<p class="notice t-message t-error">
			Use a whole number from {ORDER_RANGE.min} to {ORDER_RANGE.max.toLocaleString('en')}:
			{change.invalid.map(nameOf).join(', ')}.
		</p>
	{/if}
	{#if refused}
		<div id="order-refused" class="notice t-message t-error" role="alert" tabindex="-1">
			<strong>Not saved.</strong>
			{refused.summary}
			{#if refused.which.length}<p>Refused: {refused.which.join(', ')}.</p>{/if}
		</div>
	{/if}
</section>

<style>
	.note {
		font-size: 0.85rem;
		margin: 0.2rem 0;
	}
</style>
