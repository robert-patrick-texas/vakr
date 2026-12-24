<!--
@component
The interface annotation form (META-007, META-011, META-013; admins, and operators for the notes).

Interest, sticky, WAN circuit, the circuit's fields, capacity override, vakr
tags, and comment, with the rules of an `[[interface_annotations]]` entry. A
circuit's rates are as the interface sees them, download in and upload out,
and the labels say so even where a problem stands in for the note (E.41 #12). vakr tags are separate from the tags the
description gives the interface, which are shown but not edited here. An
interface `inventory.toml` governs (claimed) is shown read-only, each field
saying which file manages it. A circuit from hirdir has no fields here, but a
link to it (META-020). A change carries the version the form opened
(DB-003); a peer node's refusal names its primary (MPOS-003). With
`notesOnly` it has the comment and the tags alone, for an operator (E.58 #17).

Example: `<AnnotationForm annotation={a} onSaved={keep} onReload={refetch} />`
-->
<script module lang="ts">
	const FLAGS = [
		['sticky', 'Sticky', 'Keep monitoring when discovery stops seeing it.'],
		['wan_circuit', 'WAN circuit', 'Lists it with the WAN circuits.'],
		['not_wan_circuit', 'Not a WAN circuit', 'Off the WAN page, whatever a keyword says.']
	] as const;
	const BLANK_RATE = 'Blank: the port speed.';
	const TEXTS = [
		['carrier', 'Carrier', 'The company that provides the circuit.'],
		['carrier_circuit_id', 'Carrier circuit ID', 'As the carrier writes it.'],
		['enterprise_circuit_id', 'Enterprise circuit ID', 'Your own ID for the circuit.'],
		['down_mbps', 'Download rate, in (Mb/s)', `Traffic into this interface. ${BLANK_RATE}`],
		['up_mbps', 'Upload rate, out (Mb/s)', `Traffic out of this interface. ${BLANK_RATE}`],
		['port_mbps', 'Circuit port speed (Mb/s)', 'Each way. One rate alone needs it.'],
		[
			'capacity_override_bps',
			'Capacity override (b/s)',
			'Replaces every other speed, in both directions.'
		],
		['tags', 'vakr tags', 'Comma-separated; kept apart from description tags (META-013).']
	] as const;
	/** The reads that show an annotation, or measure against its rates (RATE-008). */
	const SHOWN_ON = [
		'interface',
		'interfaces',
		'device-interfaces',
		'high-priority',
		'wan',
		'graph',
		'ranking',
		'overview',
		'dashboard-view'
	];
	/** What an operator may write. */
	const NOTE_FIELDS = ['tags', 'comment'];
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
	import { TIER_VALUES, TIERS } from '#lib/format/tiers.ts';
	import { showSaved } from '#lib/query/records.ts';
	import { changed, guardUnsaved } from '#lib/state/unsaved.ts';
	import {
		annotationDraft,
		mbpsProblem,
		rateProblem,
		toAnnotationPatch
	} from './annotation-forms.ts';
	import { refusalOf, type Refusal } from './edit-forms.ts';
	import DecidedThere from './DecidedThere.svelte';
	import FormField from './FormField.svelte';

	interface Props {
		annotation: AnnotationOut;
		/** The comment and the tags alone: all that the API takes from an operator (E.56 #15). */
		notesOnly?: boolean;
		onSaved: (answer: AnnotationOut) => void;
		onReload: () => void;
	}

	const { annotation, notesOnly = false, onSaved, onReload }: Props = $props();
	// `OpenedForm` makes the form anew for each version it opens, so these are fixed.
	// svelte-ignore state_referenced_locally
	const a = annotation;
	const before = annotationDraft(a);
	const draft = $state({ ...before });
	guardUnsaved(() => changed(draft, before));
	let refusal = $state<Refusal | null>(null);
	let summary: HTMLElement | null = $state(null);
	/** What "Not marked" comes to, from the API's one rule (E.42 #2, E.52), and which step gives it. */
	const unmarked =
		a.keyword_interest === a.unmarked_interest
			? `Not marked: ${TIERS[a.unmarked_interest]}, ${a.keyword ? `by keyword ${a.keyword}` : 'from its description'}.`
			: a.rule_interest === a.unmarked_interest
				? `Not marked: ${TIERS[a.unmarked_interest]}, by a policy rule.`
				: 'Not marked: Other.';
	const owner = a.editable ? null : a.managed_by_source;
	const shut = (field: string) =>
		a.closed_fields.includes(field) || (notesOnly && !NOTE_FIELDS.includes(field));
	const client = useQueryClient();
	const local = $derived({
		port_mbps: mbpsProblem(draft.port_mbps),
		down_mbps: mbpsProblem(draft.down_mbps),
		up_mbps: mbpsProblem(draft.up_mbps),
		capacity_override_bps: rateProblem(draft.capacity_override_bps)
	});

	/**
	 * The problem of a field.
	 *
	 * @param field - The field.
	 * @returns The message, or `null`.
	 */
	function problem(field: string): string | null {
		const own = (local as Record<string, string | null>)[field] ?? null;
		return own ?? refusal?.fields[field] ?? null;
	}

	const save = createMutation(() => ({
		mutationFn: () =>
			unwrap(
				api.PATCH('/api/v1/interfaces/{interface_uuid}/annotation', {
					params: { path: { interface_uuid: a.id } },
					body: toAnnotationPatch(draft, before, a.version)
				})
			),
		onSuccess: async (answer: AnnotationOut) => {
			await showSaved(client, 'annotation', answer);
			for (const key of SHOWN_ON) {
				void client.invalidateQueries({ queryKey: [key] });
			}
			announce(answer.changes.length ? 'Annotation saved.' : 'Nothing to change.');
			onSaved(answer);
		},
		onError: async (error: unknown) => {
			refusal = refusalOf(error, 'interface');
			announce(`Not saved. ${refusal.summary}`);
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
		<p class="notice t-message t-attention" data-testid="managed-by-file">
			Managed by {owner}: change its <code>[[interface_annotations]]</code> entry there and run
			<code>vakr inventory apply</code> (META-008).
		</p>
	{/if}
	{#if a.closed_fields.length > 0 && !notesOnly}
		<DecidedThere labels={['circuit', 'WAN circuit mark']} kind="circuit" hid={a.circuit_hid} />
	{/if}
	<fieldset disabled={owner !== null}>
		<legend class="sr-only">Annotation fields</legend>
		<div class="grid">
			{#if !shut('interest')}
				<FormField
					id="ann-interest"
					label="Interest"
					note={unmarked}
					problem={problem('interest')}
					{owner}
				>
					<select
						id="ann-interest"
						aria-describedby="ann-interest-note"
						bind:value={draft.interest}
					>
						<option value="">Not marked</option>
						{#each TIER_VALUES as tier (tier)}<option value={tier}>{TIERS[tier]}</option>{/each}
					</select>
				</FormField>
			{/if}
			{#each FLAGS.filter(([f]) => !shut(f)) as [field, label, note] (field)}
				<FormField id="ann-{field}" {label} {note} problem={problem(field)} {owner}>
					<input
						id="ann-{field}"
						type="checkbox"
						aria-describedby="ann-{field}-note"
						bind:checked={draft[field]}
					/>
				</FormField>
			{/each}
			{#if !shut('circuit_type')}
				<FormField
					id="ann-circuit_type"
					label="Circuit type"
					note="What the carrier provides."
					problem={problem('circuit_type')}
					{owner}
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
						{#if a.circuit_type && !Object.hasOwn(CIRCUIT_TYPES, a.circuit_type)}
							<option value={a.circuit_type}>{a.circuit_type}</option>
						{/if}
					</select>
				</FormField>
			{/if}
			{#each TEXTS.filter(([f]) => !shut(f)) as [field, label, note] (field)}
				<FormField id="ann-{field}" {label} {note} problem={problem(field)} {owner}>
					<input
						id="ann-{field}"
						maxlength={MAX_LENGTHS[field] ?? 255}
						inputmode={INPUT_MODES[field]}
						autocomplete="off"
						aria-describedby="ann-{field}-note"
						aria-invalid={problem(field) ? 'true' : undefined}
						bind:value={draft[field]}
					/>
				</FormField>
			{/each}
			<FormField
				id="ann-comment"
				label="Comment"
				note="Up to 4,096 characters."
				problem={problem('comment')}
				{owner}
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
		<div class="notice t-message t-error" role="alert" tabindex="-1" bind:this={summary}>
			<strong>Not saved.</strong>
			{refusal.summary}
			{#if refusal.conflict}<button type="button" onclick={onReload}>
					Reload the annotation
				</button>{/if}
		</div>
	{/if}
	{#if !owner}<button type="submit" class="t-primary" disabled={save.isPending}>
			Save annotation
		</button>{/if}
</form>
