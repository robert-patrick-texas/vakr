<!--
@component
"Retire" with a confirmation step, and "Restore", for a site or a region (META-009, E.37, E.41
#8; admins only). `RetireSite` and `RetireRegion` say what holds the record and how it is sent.

Retiring is the soft delete: the record keeps its name, leaves every
choice, and nothing can name it until it is restored. It is offered only
while nothing in use is in it; otherwise the page says what is (`held`),
so it can be moved first. The API checks again and refuses with 409
`refused`. The first button only asks; the second names the record. A
refusal is said in words and announced, with Reload when someone else
changed the record. Each press leaves the keyboard on what it brought
(UI-011). A record from hirdir ends there, so it has no button (META-020).

Example: `<RetirePlace noun="site" {record} {held} {retired} {keeps} retire={send} restore={undo} {onSaved} {onReload} />`
-->
<script lang="ts" generics="R extends PlaceRecord">
	import type { Snippet } from 'svelte';
	import { goto } from '$app/navigation';
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { refreshPlaces } from '#lib/query/places.ts';
	import { showSaved } from '#lib/query/records.ts';
	import { refusalOf, sentence, type Refusal } from './edit-forms.ts';
	import type { PlaceRecord } from './place-forms.ts';
	import { inventorySource } from './source.ts';
	import SourceLink from './SourceLink.svelte';

	interface Props {
		noun: 'site' | 'region';
		record: R;
		/** What is still in it, when something is. */
		held: Snippet | null;
		/** What a retired one means. */
		retired: string;
		/** What retiring does. */
		keeps: string;
		retire: () => Promise<R>;
		restore: () => Promise<R>;
		/** The stored record after it was restored. */
		onSaved: (answer: R) => void;
		/** Read the stored record again after a conflict. */
		onReload: () => void;
	}

	const { noun, record, held, retired, keeps, retire, restore, onSaved, onReload }: Props =
		$props();
	const client = useQueryClient();
	/** The version the question was asked about: a newer one takes it back. */
	let asked = $state<number | null>(null);
	const asking = $derived(asked === record.version);
	let refused = $state<Refusal | null>(null);

	/**
	 * Ask for the confirmation, or take the question back.
	 *
	 * @param on - Whether to ask.
	 */
	function ask(on: boolean): void {
		asked = on ? record.version : null;
		void focusOn(on ? 'retire-yes' : 'retire-ask');
	}

	/**
	 * Say why a write was refused: the fields' problems where the API names any.
	 *
	 * @param error - What the request threw.
	 */
	function refuse(error: unknown): void {
		const r = refusalOf(error, noun);
		const why = record.editable ? Object.values(r.fields).join('; ') : '';
		refused = { ...r, summary: why ? `${sentence(why)}.` : r.summary };
		announce(`Not saved. ${refused.summary}`);
		void focusOn('retire-refused');
	}

	const retiring = createMutation(() => ({
		mutationFn: () => retire(),
		onSuccess: async (answer: R) => {
			refreshPlaces(client);
			announce(`Retired ${answer.name}.`);
			await goto('/sites');
			await focusOn('main');
		},
		onError: refuse
	}));
	const restoring = createMutation(() => ({
		mutationFn: () => restore(),
		onSuccess: async (answer: R) => {
			refreshPlaces(client);
			await showSaved(client, `${noun}-record`, answer);
			announce(`Restored ${answer.name}.`);
			onSaved(answer);
		},
		onError: refuse
	}));
</script>

<section class="card t-panel" aria-labelledby="retire-h">
	<h2 id="retire-h">Retire</h2>
	{#if record.closed_fields.includes('retired')}
		<p data-testid="retired-by-source">
			{#if !inventorySource()}
				vakr doesn’t follow hirdir any more. Run <code>vakr inventory adopt</code>, and you can
				retire or restore the {noun} here.
			{:else if record.retired}
				hirdir ended this {noun}. It comes back when it is in use there.
			{:else}
				hirdir decides when this {noun} ends: retire it there.
			{/if}
			<SourceLink kind={noun} hid={record.hid}>Open it in hirdir</SourceLink>
		</p>
	{:else if record.retired}
		<p>{retired}</p>
		<button
			type="button"
			onclick={() => restoring.mutate()}
			disabled={!record.editable || restoring.isPending}
		>
			Restore {noun}
		</button>
	{:else if held}
		<p data-testid="{noun}-holds">{@render held()}</p>
	{:else}
		<p>{keeps} You can restore it later.</p>
		{#if asking}
			<button
				id="retire-yes"
				type="button"
				class="t-danger"
				onclick={() => retiring.mutate()}
				disabled={retiring.isPending}
			>
				Yes, retire {record.name}
			</button>
			<button type="button" onclick={() => ask(false)}>Keep it</button>
		{:else}
			<button id="retire-ask" type="button" onclick={() => ask(true)} disabled={!record.editable}>
				Retire {noun}
			</button>
		{/if}
	{/if}
	{#if refused}
		<div id="retire-refused" class="notice t-message t-error" role="alert" tabindex="-1">
			<strong>Not saved.</strong>
			{refused.summary}
			{#if refused.conflict}
				<button type="button" onclick={onReload}>Reload the {noun}</button>
			{/if}
		</div>
	{/if}
</section>
