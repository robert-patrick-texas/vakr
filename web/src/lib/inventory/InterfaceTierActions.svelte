<!--
@component
Actions on the interfaces selected on a device's page (META-011, E.45 #20, #21; admins only).

The admin ticks interfaces in the Primary, Other and Ignored tables, picks an
action, and applies it in one change, all or nothing: set High priority,
Primary or Other, Ignore, or stop ignoring. Stop ignoring takes the mark away,
so the interface goes back to the tier it has without a mark: its description's
keyword, then a policy rule, else Other (E.52 #20).
When `inventory.toml` governs a selected interface, or an interface to ignore
carries a circuit, nothing changes and the notice names each one. The selection
count is announced. The request carries the CSRF token and is never retried. Each press
leaves the keyboard on what it brought: the outcome, the refusal, or the count (UI-011,
E.55 #21).

Example: `<InterfaceTierActions {deviceId} {selected} {labels} {shown} onClear={clear} />`
-->
<script lang="ts">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import { ApiFailure } from '#lib/api/errors.ts';
	import type { TagChangeOut } from '#lib/api/types.ts';
	import { refusalOf } from '#lib/inventory/edit-forms.ts';
	import { sentences } from '#lib/format/sentences.ts';
	import SelectedAway from './SelectedAway.svelte';

	/** Interfaces one change may name (E.45 #20). */
	const MAX = 1000;
	const ACTIONS = [
		['high', 'Set High priority'],
		['primary', 'Set Primary'],
		['secondary', 'Set Other'],
		['ignored', 'Ignore'],
		['unignore', 'Stop ignoring']
	] as const;
	type Action = (typeof ACTIONS)[number][0];

	interface Props {
		deviceId: string;
		/** Selected interface UUIDs. */
		selected: string[];
		/** Interface UUID to its name, for the rows seen so far. */
		labels: Record<string, string>;
		/** The UUIDs of the rows that the tables show. */
		shown: string[];
		/** Clear the selection. */
		onClear: () => void;
	}

	const { deviceId, selected, labels, shown, onClear }: Props = $props();
	const client = useQueryClient();
	let action = $state<Action>('ignored');
	let outcome = $state<string | null>(null);
	let refused = $state<{ summary: string; which: string[] } | null>(null);
	const ready = $derived(selected.length > 0 && selected.length <= MAX);

	/** Clear the selection. That disables the button pressed, so the count takes the focus. */
	function clear(): void {
		onClear();
		void focusOn('tier-status');
	}

	const apply = createMutation(() => ({
		mutationFn: () =>
			unwrap(
				api.POST('/api/v1/devices/{device_uuid}/interfaces/tier', {
					params: { path: { device_uuid: deviceId } },
					body: { interfaces: selected, tier: action === 'unignore' ? null : action }
				})
			),
		onSuccess: (answer: TagChangeOut) => {
			refused = null;
			outcome = `Changed ${answer.changed.length}; ${answer.unchanged.length} already so.`;
			announce(outcome);
			for (const key of ['device-interfaces', 'interfaces', 'annotation']) {
				void client.invalidateQueries({ queryKey: [key] });
			}
			clear();
		},
		onError: (error: unknown) => {
			const r = refusalOf(error, 'selection');
			const keys = Object.keys(r.fields).filter((key) => /^interfaces\[\d+\]$/.test(key));
			const which = keys.map((key) => {
				const n = Number(key.slice('interfaces['.length, -1));
				return labels[selected[n] ?? ''] ?? `interface ${n + 1}`;
			});
			// A 422 names its reason in each field, such as a circuit that can't be ignored.
			const invalid = error instanceof ApiFailure && error.kind === 'invalid' && keys.length > 0;
			const reasons = [...new Set(keys.map((key) => r.fields[key]))].join(' ');
			const summary = invalid ? reasons : r.summary;
			refused = { summary, which };
			outcome = null;
			announce(summary);
			void focusOn('tier-refused');
		}
	}));
</script>

<section class="card t-panel bulk" aria-labelledby="tier-h">
	<h3 id="tier-h">Change selected interfaces</h3>
	<form
		class="row"
		onsubmit={(e) => {
			e.preventDefault();
			if (ready) apply.mutate();
		}}
	>
		<label for="tier-action">Action</label>
		<select id="tier-action" bind:value={action} aria-describedby="tier-note">
			{#each ACTIONS as [value, words] (value)}<option {value}>{words}</option>{/each}
		</select>
		<button type="submit" disabled={!ready || apply.isPending}>Apply to {selected.length}</button>
		<button type="button" onclick={clear} disabled={selected.length === 0}>
			Clear selection
		</button>
	</form>
	<p id="tier-note" class="muted note">
		vakr doesn't poll an Ignored interface: no traffic, status or graphs. Stop ignoring gives back
		the tier it has without a mark. An interface with a circuit can't be ignored. At most {MAX} interfaces
		per change.
	</p>
	<p id="tier-status" role="status" tabindex="-1" data-testid="tier-status">
		{sentences(`${selected.length} selected.`, outcome)}
	</p>
	<SelectedAway {selected} {labels} {shown} />
	{#if refused}
		<div id="tier-refused" class="notice t-message t-error" role="alert" tabindex="-1">
			<strong>Not changed.</strong>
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
	label {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
	}
</style>
