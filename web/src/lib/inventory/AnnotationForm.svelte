<!--
@component
The interface annotation form (META-007, META-011, META-013; admins only).

Interest, sticky, WAN circuit, the circuit's fields, capacity override, vakr
tags, and comment, with the rules of an `[[interface_annotations]]` entry. A
circuit's rates are as the interface sees them, download in and upload out,
and the labels say so even where a problem stands in for the note (E.41 #12). vakr tags are separate from the tags the
description gives the interface, which are shown but not edited here. An
interface `inventory.toml` governs (claimed) is shown read-only, each field
saying which file manages it. A change carries the version the form opened
(DB-003); a peer node's refusal names its primary (MPOS-003).

Example: `<AnnotationForm annotation={a} onSaved={keep} onReload={refetch} />`
-->
<script module lang="ts">
	const ONE_RATE = 'One rate alone counts in both directions.';
	const TEXTS = [
		['carrier', 'Carrier', 'The company that provides the circuit.'],
		['carrier_circuit_id', 'Carrier circuit ID', 'As the carrier writes it.'],
		['enterprise_circuit_id', 'Enterprise circuit ID', 'Your own ID for the circuit.'],
		['down_mbps', 'Download rate, in (Mbit/s)', `Traffic into this interface. ${ONE_RATE}`],
		['up_mbps', 'Upload rate, out (Mbit/s)', `Traffic out of this interface. ${ONE_RATE}`],
		['port_mbps', 'Circuit port speed (Mbit/s)', 'Counts in both directions when no rate is set.'],
		[
			'capacity_override_bps',
			'Capacity override (bit/s)',
			'Replaces every other speed, in both directions.'
		],
		['tags', 'vakr tags', 'Comma-separated; kept apart from description tags (META-013).']
	] as const;
	const MAX_LENGTHS: Record<string, number> = { tags: 4096, enterprise_circuit_id: 100 };
	const INPUT_MODES: Record<string, 'numeric' | 'decimal'> = {
		down_mbps: 'decimal',
		up_mbps: 'decimal',
		port_mbps: 'decimal',
		capacity_override_bps: 'numeric'
	};
</script>

<script lang="ts">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { tick } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { AnnotationOut } from '#lib/api/types.ts';
	import { CIRCUIT_TYPES } from '#lib/format/circuits.ts';
	import {
		annotationDraft,
		mbpsProblem,
		rateProblem,
		toAnnotationPatch
	} from './annotation-forms.ts';
	import { refusalOf, type Refusal } from './edit-forms.ts';
	import FormField from './FormField.svelte';

	interface Props {
		annotation: AnnotationOut;
		onSaved: (answer: AnnotationOut) => void;
		onReload: () => void;
	}

	const { annotation, onSaved, onReload }: Props = $props();
	// The panel re-creates the form for each version (`{#key}`), so these are fixed.
	// svelte-ignore state_referenced_locally
	const a = annotation;
	const before = annotationDraft(a);
	const draft = $state({ ...before });
	let refusal = $state<Refusal | null>(null);
	let summary: HTMLElement | null = $state(null);
	const owner = a.editable ? null : a.managed_by_source;
	const client = useQueryClient();
	const local = $derived({
		port_mbps: mbpsProblem(draft.port_mbps),
		down_mbps: mbpsProblem(draft.down_mbps),
		up_mbps: mbpsProblem(draft.up_mbps),
		capacity_override_bps: rateProblem(draft.capacity_override_bps)
	});

	/**
	 * The problem or ownership note of a field.
	 *
	 * @param field - The field.
	 * @returns The message, or `null`.
	 */
	function problem(field: string): string | null {
		const own = (local as Record<string, string | null>)[field] ?? null;
		return own ?? refusal?.fields[field] ?? (owner ? `Managed by ${owner}.` : null);
	}

	const save = createMutation(() => ({
		mutationFn: () =>
			unwrap(
				api.PATCH('/api/v1/interfaces/{interface_uuid}/annotation', {
					params: { path: { interface_uuid: a.id } },
					body: toAnnotationPatch(draft, before, a.version)
				})
			),
		onSuccess: (answer: AnnotationOut) => {
			client.setQueryData(['annotation', answer.id], answer);
			for (const key of ['interface', 'interfaces', 'device-interfaces', 'high-priority', 'wan']) {
				void client.invalidateQueries({ queryKey: [key] });
			}
			announce(answer.changes.length ? 'Annotation saved.' : 'Nothing to change.');
			onSaved(answer);
		},
		onError: async (error: unknown) => {
			refusal = refusalOf(error, 'interface');
			announce(refusal.summary);
			await tick();
			summary?.focus();
		}
	}));
</script>

<form
	class="inventory-form"
	aria-label="Annotation"
	onsubmit={(e) => {
		e.preventDefault();
		if (Object.values(local).every((p) => p === null)) save.mutate();
	}}
>
	{#if owner}
		<p class="notice notice-amber" data-testid="managed-by-file">
			Managed by {owner}: change its <code>[[interface_annotations]]</code> entry there and run
			<code>vakr inventory apply</code> (META-008).
		</p>
	{/if}
	<fieldset disabled={owner !== null}>
		<legend class="sr-only">Annotation fields</legend>
		<div class="grid">
			<FormField
				id="ann-interest"
				label="Interest"
				note="High priority is the primary class (META-011)."
				problem={problem('interest')}
			>
				<select id="ann-interest" aria-describedby="ann-interest-note" bind:value={draft.interest}>
					<option value="primary">High priority (primary)</option>
					<option value="secondary">Other (secondary)</option>
				</select>
			</FormField>
			{#each [['sticky', 'Sticky', 'Keep monitoring when discovery stops seeing it.'], ['wan_circuit', 'WAN circuit', 'Lists it with the WAN circuits.']] as const as [field, label, note] (field)}
				<FormField id="ann-{field}" {label} {note} problem={problem(field)}>
					<input
						id="ann-{field}"
						type="checkbox"
						aria-describedby="ann-{field}-note"
						bind:checked={draft[field]}
					/>
				</FormField>
			{/each}
			<FormField
				id="ann-circuit_type"
				label="Circuit type"
				note="What the carrier provides."
				problem={problem('circuit_type')}
			>
				<select
					id="ann-circuit_type"
					aria-describedby="ann-circuit_type-note"
					bind:value={draft.circuit_type}
				>
					<option value="">Not set</option>
					{#each Object.entries(CIRCUIT_TYPES) as [value, text] (value)}
						<option {value}>{text}</option>
					{/each}
				</select>
			</FormField>
			{#each TEXTS as [field, label, note] (field)}
				<FormField id="ann-{field}" {label} {note} problem={problem(field)}>
					<input
						id="ann-{field}"
						maxlength={MAX_LENGTHS[field] ?? 255}
						inputmode={INPUT_MODES[field]}
						autocomplete="off"
						aria-describedby="ann-{field}-note"
						aria-invalid={problem(field) && !owner ? 'true' : undefined}
						bind:value={draft[field]}
					/>
				</FormField>
			{/each}
			<FormField
				id="ann-comment"
				label="Comment"
				note="Up to 4,096 characters."
				problem={problem('comment')}
			>
				<textarea
					id="ann-comment"
					rows="2"
					maxlength="4096"
					aria-describedby="ann-comment-note"
					bind:value={draft.comment}></textarea>
			</FormField>
		</div>
	</fieldset>
	{#if refusal}
		<div class="notice notice-red" role="alert" tabindex="-1" bind:this={summary}>
			<strong>Not saved.</strong>
			{refusal.summary}
			{#if refusal.conflict}<button type="button" onclick={onReload}>
					Reload the annotation
				</button>{/if}
		</div>
	{/if}
	{#if !owner}<button type="submit" disabled={save.isPending}>Save annotation</button>{/if}
</form>

<style>
	.inventory-form fieldset {
		border: none;
		margin: 0;
		padding: 0;
	}
	.grid {
		display: grid;
		grid-template-columns: max-content minmax(12rem, 32rem);
		gap: 0.6rem 0.8rem;
		align-items: start;
		margin-bottom: var(--gap);
	}
	/* A narrow screen has no room beside the labels: each stands over its field. */
	@media (max-width: 40rem) {
		.grid {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
