<!--
@component
The part Collectors of the Admin page: every collector, what a new device gets from it, and Retire or
Restore (MPOS-012, MPOS-013, ADR-042; Appendix E.89, E.90; admins only).

Each row says what the collector does now and how many devices it polls. A collector that is gone for
good is retired here. Its history stays, and its name is free for the node that is built in its place.
vakr refuses this node's own, one that still reports, and one without which a device would have no
collector; the refusal says what to do first. The first press only asks. Each press leaves the keyboard
on what it brought (UI-011). A command adds a collector, because that prints a token, which no page
shows.

Example: `<CollectorList />`
-->
<script lang="ts">
	import { createMutation, createQuery, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { CollectorMode, CollectorRecord } from '#lib/api/types.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { MODE_CHOICES, MODE_LABELS } from '#lib/format/collector-modes.ts';
	import { standingText } from '#lib/format/collector-standing.ts';
	import { collectorRecordsQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { guardUnsaved } from '#lib/state/unsaved.ts';
	import { refusalOf, sentence } from './edit-forms.ts';

	const client = useQueryClient();
	const records = createQuery(() => collectorRecordsQuery());
	const shown = $derived(pageState(records, { isEmpty: (d) => d.rows.length === 0 }));
	/** The collector that the page asks about. */
	let asking = $state<string | null>(null);
	/** A start mode that a person picked and did not save, by collector. */
	let picked = $state<Record<string, CollectorMode>>({});
	let outcome = $state('');
	/** What the change did besides, and what is left to do. */
	let notes = $state<string[]>([]);
	let refused = $state<string | null>(null);

	/**
	 * Ask whether to retire a collector, or take the question back.
	 *
	 * @param c - The collector.
	 * @param on - Whether to ask.
	 */
	function ask(c: CollectorRecord, on: boolean): void {
		asking = on ? c.id : null;
		void focusOn(`${on ? 'yes' : 'ask'}-${c.id}`);
	}

	type Changed = { name: string; notes: string[] };

	const open = (c: CollectorRecord) => (picked[c.id] ?? c.starts) !== c.starts;

	/**
	 * Take the marks of a command out of the words of vakr: they are for the eye.
	 *
	 * @param text - The words.
	 * @returns What a screen reader shall say.
	 */
	const spoken = (text: string) => text.replaceAll('`', '');

	/**
	 * Say what a change did, and read every list again: each one names the collectors.
	 *
	 * @param text - What it did.
	 * @param left - What is left to do.
	 */
	async function done(text: string, left: string[]): Promise<void> {
		[asking, refused, outcome, notes] = [null, null, text, left];
		announce([text, ...left.map((note) => `${spoken(sentence(note))}.`)].join(' '));
		void focusOn('collectors-status');
		await client.invalidateQueries();
	}

	/**
	 * Say why vakr refused a change.
	 *
	 * @param error - What the request threw.
	 */
	function failed(error: unknown): void {
		const r = refusalOf(error, 'collector');
		[asking, outcome, notes, refused] = [null, '', [], r.summary];
		announce(`Not saved. ${spoken(r.summary)}`);
		void focusOn('collectors-refused');
		if (r.conflict) void client.invalidateQueries({ queryKey: ['collector-records'] });
	}

	const change = createMutation(() => ({
		mutationFn: (c: CollectorRecord) => {
			const sent = { params: { path: { collector_uuid: c.id } }, body: { version: c.version } };
			return unwrap(
				c.standing === 'retired'
					? api.POST('/api/v1/collectors/{collector_uuid}/restore', sent)
					: api.POST('/api/v1/collectors/{collector_uuid}/retire', sent)
			);
		},
		onSuccess: (a: Changed, c: CollectorRecord) =>
			done(
				c.standing === 'retired'
					? `Restored ${a.name}. The choices made for it count again.`
					: `Retired ${c.name}. It is now “${a.name}”.`,
				a.notes
			),
		onError: failed
	}));

	const start = createMutation(() => ({
		mutationFn: ({ c, mode }: { c: CollectorRecord; mode: CollectorMode }) =>
			unwrap(
				api.POST('/api/v1/collectors/{collector_uuid}/start', {
					params: { path: { collector_uuid: c.id } },
					body: { version: c.version, mode }
				})
			),
		onSuccess: async (a: Changed, { c, mode }) => {
			await done(`A new device gets ${MODE_LABELS[mode]} from ${c.name}.`, a.notes);
			picked = Object.fromEntries(Object.entries(picked).filter(([id]) => id !== c.id));
		},
		onError: failed
	}));
	guardUnsaved(() => !start.isPending && (records.data?.rows ?? []).some(open));
</script>

{#snippet words(text: string)}
	{#each text.split('`') as part, n (n)}{#if n % 2}<code>{part}</code>{:else}{part}{/if}{/each}
{/snippet}

<section class="card t-panel" aria-labelledby="collectors-h">
	<h2 id="collectors-h">Collectors</h2>
	<p>
		Retire a collector that is gone for good. Its history stays, and its name is free for a new
		node. On, Ping only and Off count its devices. To add a collector, run
		<code>sudo vakr collector add NAME</code> on the primary node.
	</p>
	<PageStatus state={shown} label="Collectors" emptyText="No collector has started yet.">
		{#snippet children(d)}
			<div class="table-wrap">
				<table class="density-compact" data-testid="collector-list">
					<caption class="sr-only">Every collector, the retired ones last</caption>
					<thead>
						<tr>
							<th scope="col">Collector</th>
							<th scope="col">Position</th>
							<th scope="col">State</th>
							{#each Object.values(MODE_LABELS) as label (label)}
								<th scope="col" class="num">{label}</th>
							{/each}
							<th scope="col">New devices get</th>
							<th scope="col"><span class="sr-only">Actions</span></th>
							<th scope="col">ID</th>
						</tr>
					</thead>
					<tbody>
						{#each d.rows as c (c.id)}
							<tr data-collector={c.id}>
								<th scope="row">
									{c.name}{#if c.own}&nbsp;<span class="muted">(this node)</span>{/if}
								</th>
								<td>{c.position}</td>
								<td>{standingText(c, masterZone())}</td>
								{#each [c.devices_on, c.devices_ping, c.devices_off] as count, n (n)}
									<td class="num">{count ?? '–'}</td>
								{/each}
								<td>
									{#if c.standing === 'retired'}
										–
									{:else}
										<form
											class="row"
											onsubmit={(e) => {
												e.preventDefault();
												start.mutate({ c, mode: picked[c.id] ?? c.starts });
											}}
										>
											<select
												aria-label="What a new device gets from {c.name}"
												bind:value={() => picked[c.id] ?? c.starts, (mode) => (picked[c.id] = mode)}
											>
												{#each MODE_CHOICES as [value, label] (value)}
													<option {value}>{label}</option>
												{/each}
											</select>
											<button
												type="submit"
												aria-label="Save {c.name}"
												disabled={!open(c) || start.isPending}
											>
												Save
											</button>
										</form>
									{/if}
								</td>
								<td>
									{#if c.standing === 'retired'}
										<button
											type="button"
											aria-label="Restore {c.name}"
											disabled={change.isPending}
											onclick={() => change.mutate(c)}
										>
											Restore
										</button>
									{:else if asking === c.id}
										<button
											id="yes-{c.id}"
											type="button"
											class="t-danger"
											disabled={change.isPending}
											onclick={() => change.mutate(c)}
										>
											Yes, retire {c.name}
										</button>
										<button type="button" onclick={() => ask(c, false)}>Keep it</button>
									{:else if !c.own}
										<button
											id="ask-{c.id}"
											type="button"
											aria-label="Retire {c.name}"
											onclick={() => ask(c, true)}
										>
											Retire
										</button>
									{/if}
								</td>
								<td class="muted mono id">{c.id}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/snippet}
	</PageStatus>
	<div id="collectors-status" role="status" tabindex="-1">
		{outcome}
		{#if notes.length > 0}
			<ul>
				{#each notes as note (note)}<li>{@render words(sentence(note))}</li>{/each}
			</ul>
		{/if}
	</div>
	{#if refused}
		<div id="collectors-refused" class="notice t-message t-error" role="alert" tabindex="-1">
			<strong>Not saved.</strong>
			{@render words(refused)}
		</div>
	{/if}
</section>

<style>
	form {
		display: inline-flex;
	}
	.id {
		font-size: 0.75rem;
	}
</style>
