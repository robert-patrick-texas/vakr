<!--
@component
"Retire" with a confirmation step, and "Restore", for a site or a region (META-009, E.37, E.41
#8; admins only). `RetireSite` and `RetireRegion` say what holds the record and how it is sent.

Retiring is the soft delete: the record keeps its name, leaves every
choice, and nothing can name it until it is restored. It is offered only
while nothing in use is in it; otherwise the page says what is (`held`),
so it can be moved first. The API checks again and refuses with 409
`refused`. The first button only asks; the second names the record. A
refusal is said in words and announced.

Example: `<RetirePlace noun="site" {record} {held} {retired} {keeps} retire={send} restore={undo} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { goto } from '$app/navigation';
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { refusalOf } from './edit-forms.ts';
	import type { PlaceRecord } from './place-forms.ts';

	interface Props {
		noun: 'site' | 'region';
		record: PlaceRecord;
		/** What is still in it, when something is. */
		held: Snippet | null;
		/** What a retired one means. */
		retired: string;
		/** What retiring does. */
		keeps: string;
		retire: () => Promise<PlaceRecord>;
		restore: () => Promise<PlaceRecord>;
	}

	const { noun, record, held, retired, keeps, retire, restore }: Props = $props();
	const client = useQueryClient();
	let asking = $state(false);
	let refused = $state<string | null>(null);

	/**
	 * Refresh what lists or picks places, and their records, then say what happened.
	 *
	 * @param said - The outcome in words.
	 */
	function done(said: string): void {
		refused = null;
		for (const key of ['catalog', 'site-record', 'region-record']) {
			void client.invalidateQueries({ queryKey: [key] });
		}
		announce(said);
	}

	/**
	 * Say why a write was refused: the fields' problems where the API names any.
	 *
	 * @param error - What the request threw.
	 */
	function refuse(error: unknown): void {
		const { summary, fields } = refusalOf(error, noun);
		const why = record.editable ? Object.values(fields).join('; ') : '';
		refused = why ? `Not saved: ${why}.` : summary;
		announce(refused);
	}

	const retiring = createMutation(() => ({
		mutationFn: () => retire(),
		onSuccess: (answer: PlaceRecord) => {
			done(`Retired ${answer.name}.`);
			void goto('/sites');
		},
		onError: refuse
	}));
	const restoring = createMutation(() => ({
		mutationFn: () => restore(),
		onSuccess: (answer: PlaceRecord) => done(`Restored ${answer.name}.`),
		onError: refuse
	}));
</script>

<section class="card" aria-labelledby="retire-h">
	<h2 id="retire-h">Retire</h2>
	{#if record.retired}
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
			<button type="button" onclick={() => retiring.mutate()} disabled={retiring.isPending}>
				Yes, retire {record.name}
			</button>
			<button type="button" onclick={() => (asking = false)}>Keep it</button>
		{:else}
			<button type="button" onclick={() => (asking = true)} disabled={!record.editable}>
				Retire {noun}
			</button>
		{/if}
	{/if}
	{#if refused}<p class="notice notice-red" role="alert">{refused}</p>{/if}
</section>
