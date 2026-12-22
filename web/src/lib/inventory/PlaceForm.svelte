<!--
@component
The add/edit form of a site or a region (META-006, META-008, META-014, DB-003, E.37, E.41;
admins only). `SiteForm` and `RegionForm` say which fields it has and how it saves.

The API applies the rules of `inventory.toml` to the fields, and every
problem it names is shown beside its field. A record that the file manages
is shown read-only, each field saying which file manages it (META-008). A
record from hirdir has only the fields that stay vakr's own (META-020). A
change carries the version the form opened: when someone else saved in
between, the form says so and offers to reload instead of overwriting. On a
peer node the API refuses and the message names the primary (MPOS-003).
Writes carry the CSRF token and are never retried.

Example: `<PlaceForm noun="site" {record} {fields} {before} {regions} {save} {onSaved} />`
-->
<script lang="ts" generics="F extends string, R extends PlaceRecord">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { tick } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { refreshPlaces } from '#lib/query/places.ts';
	import { showSaved } from '#lib/query/records.ts';
	import type { Choice } from '#lib/state/places.ts';
	import { refusalOf, type Refusal } from './edit-forms.ts';
	import DecidedThere from './DecidedThere.svelte';
	import FormField from './FormField.svelte';
	import type { Draft } from './bodies.ts';
	import type { PlaceRecord } from './place-forms.ts';

	interface Props {
		noun: 'site' | 'region';
		/** The stored record, or null to add one. */
		record: R | null;
		/** Each field with its label, its note, and its length where that is not 255, in order. */
		fields: readonly (readonly [field: F, label: string, note: string, length?: number])[];
		/** The inputs as the form opens. */
		before: Draft<F>;
		/** The field that chooses a region, and what it offers. */
		choice: { field: F; regions: Choice[] };
		/** Send the draft. */
		save: (draft: Draft<F>) => Promise<R>;
		/** Read the stored record again after a conflict. */
		onReload?: () => void;
		/** The stored record after a save; the page shows it and opens the new version. */
		onSaved: (answer: R) => void;
	}

	const { noun, record, fields, before, choice, save, onReload, onSaved }: Props = $props();
	// `OpenedForm` makes the form anew for each version it opens, so these are fixed.
	// svelte-ignore state_referenced_locally
	const current = record;
	// svelte-ignore state_referenced_locally
	const draft: Draft<F> = $state({ ...before });
	let refusal = $state<Refusal | null>(null);
	let summary: HTMLElement | null = $state(null);
	const client = useQueryClient();
	const editable = current?.editable ?? true;
	const owner = current && !current.editable ? current.managed_by_source : null;
	const shut = (field: F) => current?.closed_fields.includes(field) ?? false;

	const write = createMutation(() => ({
		mutationFn: () => save(draft),
		onSuccess: async (answer: R) => {
			refusal = null;
			refreshPlaces(client);
			if (current) await showSaved(client, `${noun}-record`, answer);
			announce(answer.changes.length ? `Saved ${answer.name}.` : 'Nothing to change.');
			onSaved(answer);
		},
		onError: async (error: unknown) => {
			refusal = refusalOf(error, noun);
			// The region may have been retired since the choices were read.
			if (refusal.fields[choice.field]) {
				void client.invalidateQueries({ queryKey: ['catalog', 'regions'] });
			}
			announce(`Not saved. ${refusal.summary}`);
			await tick();
			summary?.focus();
		}
	}));
</script>

<form
	class="inventory-form"
	aria-label={current ? `Edit ${current.name}` : `Add a ${noun}`}
	onsubmit={(e) => {
		e.preventDefault();
		write.mutate();
	}}
>
	{#if owner}
		<p class="notice t-message t-attention" data-testid="managed-by-file">
			Managed by {owner}: change it there and run <code>vakr inventory apply</code> (META-008).
		</p>
	{/if}
	<DecidedThere
		labels={fields.filter(([f]) => shut(f)).map(([, label]) => label)}
		kind={noun}
		hid={current?.hid}
	/>
	<fieldset disabled={!editable}>
		<legend class="sr-only">{noun === 'site' ? 'Site' : 'Region'} fields</legend>
		<div class="grid">
			{#each fields.filter(([f]) => !shut(f)) as [field, label, note, length] (field)}
				{const id = $derived(`${noun}-${field}`)}
				{const invalid = $derived(refusal?.fields[field])}
				{const said = $derived({
					id,
					'aria-describedby': `${id}-note`,
					'aria-invalid': invalid ? ('true' as const) : undefined
				})}
				<FormField {id} {label} {note} problem={invalid ?? (owner ? `Managed by ${owner}.` : null)}>
					{#if field === 'description'}
						<textarea rows="2" maxlength="4096" {...said} bind:value={draft[field]}></textarea>
					{:else if field === choice.field}
						<select {...said} bind:value={draft[field]}>
							<option value="">None</option>
							{#each choice.regions as r (r.id)}<option value={r.id}>{r.label}</option>{/each}
						</select>
					{:else}
						<input
							required={field === 'name'}
							maxlength={length ?? 255}
							autocomplete="off"
							{...said}
							bind:value={draft[field]}
						/>
					{/if}
				</FormField>
			{/each}
		</div>
	</fieldset>
	{#if refusal}
		<div class="notice t-message t-error" role="alert" tabindex="-1" bind:this={summary}>
			<strong>Not saved.</strong>
			{refusal.summary}
			{#if refusal.conflict && onReload}
				<button type="button" onclick={onReload}>Reload the {noun}</button>
			{/if}
		</div>
	{/if}
	<div class="row">
		{#if editable}<button type="submit" class="t-primary" disabled={write.isPending}>
				{current ? 'Save changes' : `Add ${noun}`}
			</button>{/if}
		<a href="/sites">{current ? 'Back to sites' : 'Cancel'}</a>
	</div>
</form>
