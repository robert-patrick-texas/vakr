<!--
@component
Say how one collector polls the selected devices: On, Ping only or Off (MPOS-009, ADR-042; Appendix
E.88).

It stands in the panel of the selected devices, which shows what a change did or why it was refused.
The choice for the other collector stays. A node with one collector has nothing to choose, so it
shows nothing there.

Example: `<BulkCollector {selected} {ready} {collectors} note="bulk-note" onDone={done} onRefused={refuse} />`
-->
<script lang="ts">
	import { createMutation } from '@tanstack/svelte-query';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { BulkOut, CollectorMode } from '#lib/api/types.ts';
	import { MODE_CHOICES, MODE_LABELS } from '#lib/format/collector-modes.ts';
	import { some } from '#lib/format/counts.ts';
	import type { FilterOptions } from '#lib/state/filters.ts';

	interface Props {
		/** Selected device UUIDs. */
		selected: string[];
		/** The selection fits one change. */
		ready: boolean;
		/** The collectors, by position. */
		collectors: FilterOptions['collectors'];
		/** The element that describes the panel's controls. */
		note: string;
		/** Says what the change did. */
		onDone: (said: string) => void;
		/** Says why it was refused. */
		onRefused: (error: unknown) => void;
	}

	const { selected, ready, collectors, note, onDone, onRefused }: Props = $props();
	let collector = $state('');
	let mode = $state<CollectorMode | ''>('');

	const save = createMutation(() => ({
		mutationFn: (to: CollectorMode) =>
			unwrap(
				api.POST('/api/v1/devices/collector', { body: { devices: selected, collector, mode: to } })
			),
		onSuccess: (a: BulkOut, to: CollectorMode) => {
			const at = collectors.find((c) => c.id === collector)?.name ?? collector;
			onDone(
				`Set ${at} to ${MODE_LABELS[to]} for ${some(a.changed.length, 'device')}; ${a.unchanged.length} had it already.`
			);
		},
		onError: (error: unknown) => onRefused(error)
	}));
</script>

{#if collectors.length > 1}
	<label>
		Collector
		<select bind:value={collector} aria-describedby={note} data-testid="bulk-collector">
			<option value="" disabled>Choose a collector</option>
			{#each collectors as c (c.id)}<option value={c.id}>{c.name}</option>{/each}
		</select>
	</label>
	<label>
		<span class="sr-only">Set the collector to</span>
		<select bind:value={mode} aria-describedby={note}>
			<option value="" disabled>On, Ping only or Off</option>
			{#each MODE_CHOICES as [value, label] (value)}<option {value}>{label}</option>{/each}
		</select>
	</label>
	<button
		type="button"
		onclick={() => mode && save.mutate(mode)}
		disabled={!ready || !collector || !mode || save.isPending}
		data-testid="bulk-collector-set"
	>
		Set collector for {selected.length}
	</button>
{/if}

<style>
	label {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
	}
</style>
