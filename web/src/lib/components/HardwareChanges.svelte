<!--
@component
A device's hardware changes, newest first, as a part of its page that opens (ADR-038, E.46 #8,
#64; E.58 #3). The newest 10 show at first; a button shows all that vakr keeps, at most 200. Each value
is what the device reported: Svelte escapes it, and a long one wraps. "—" alone means no value:
it appeared or went. A blank answer says "left blank". The list is read again only when the
hardware view shows a newer read (E.48).

Example: `<HardwareChanges deviceId={id} newest={read_at} zone="America/New_York" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { formatZoned } from '#lib/format/time.ts';
	import { hardwareHistoryQuery } from '#lib/query/reads.ts';
	import OpenPart from './OpenPart.svelte';

	interface Props {
		/** The device's UUID. */
		deviceId: string;
		/** The hardware view's newest `read_at`, or `null` with no read. */
		newest: string | null;
		/** The master time zone. */
		zone: string;
	}

	/** Changes shown at first (E.46 #64). */
	const FIRST = 10;

	const { deviceId, newest, zone }: Props = $props();
	const history = createQuery(() => hardwareHistoryQuery(deviceId, newest));
	let all = $state(false);
</script>

{#snippet side(value: string | null)}
	{#if value === null}—{:else if value === ''}<span class="muted">
			— (left blank)
		</span>{:else}{value}{/if}
{/snippet}

{#if history.data}
	{const changes = $derived(history.data.changes)}
	<OpenPart
		title="Hardware changes"
		note={changes.length === 0
			? 'none yet'
			: `${changes.length}, newest ${formatZoned(changes[0]?.changed_at, zone).slice(0, 10)}`}
	>
		{#if changes.length === 0}
			<p class="muted" data-testid="hardware-changes-none">None yet.</p>
		{:else}
			<div class="table-wrap">
				<table class="density-compact" data-testid="hardware-changes">
					<caption class="sr-only">Hardware changes, newest first</caption>
					<thead>
						<tr>
							<th scope="col">When</th>
							<th scope="col">Set</th>
							<th scope="col">Object</th>
							<th scope="col">Row</th>
							<th scope="col">Before</th>
							<th scope="col">After</th>
							<th scope="col">Source</th>
						</tr>
					</thead>
					<tbody>
						{#each all ? changes : changes.slice(0, FIRST) as c (c.id)}
							<tr>
								<td>{formatZoned(c.changed_at, zone)}</td>
								<td>{c.set_name}</td>
								<td>{c.object_name}</td>
								<td class="value">{c.row_index}</td>
								<td class="value">{@render side(c.old_value)}</td>
								<td class="value">{@render side(c.new_value)}</td>
								<td>{c.source}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if changes.length > FIRST}
				<button type="button" aria-expanded={all} onclick={() => (all = !all)}>
					{all ? `Show the newest ${FIRST}` : `Show all ${changes.length}`}
				</button>
			{/if}
		{/if}
	</OpenPart>
{/if}

<style>
	.value {
		overflow-wrap: anywhere;
		max-width: 24rem;
	}
	button {
		margin-top: 0.3rem;
	}
</style>
