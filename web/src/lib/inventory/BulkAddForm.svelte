<!--
@component
Add several devices at once: one line for each name and poll address, and fields they share
(E.45, META-010; admins only).

The box sits to the right of the shared fields, and below them on a narrow
screen. **Check** sends the list with `check_only` and shows a table of each
line and its problem; a line the box can't read is named without a request.
**Add N devices** is offered once a check of this list and these fields is
clean: the API adds them all or none, so a problem found since (someone
took a name) is shown the same way. A shared field's problem shows beside
the field.

Example: `<BulkAddForm onAdded={(answer) => (added = answer)} />`
-->
<script lang="ts">
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { tick } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { ApiFailure } from '#lib/api/errors.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { DeviceBatchIn, DeviceBatchOut } from '#lib/api/types.ts';
	import { createBody } from './bodies.ts';
	import {
		MAX_DEVICES,
		SHARED_FIELDS,
		placeProblems,
		readBox,
		type BoxLine,
		type Named,
		type Placed
	} from './bulk-add.ts';
	import { some } from '#lib/format/counts.ts';
	import DeviceFields from './DeviceFields.svelte';
	import { emptyDevice, refusalOf } from './edit-forms.ts';

	interface Props {
		/** What the API added; the page shows it. */
		onAdded: (answer: DeviceBatchOut) => void;
	}

	/** One request: its body, the box and fields it was of, and the box's lines then. */
	interface Sent {
		body: DeviceBatchIn;
		of: string;
		lines: BoxLine[];
		/** The lines sent, in order: the API's `devices[n]`. */
		sent: BoxLine[];
	}

	/** The last check: what it was of, and what it found. */
	interface Checked {
		of: string;
		/** An add was refused, not only checked. */
		refused: boolean;
		lines: BoxLine[];
		placed: Placed;
		warnings: string[];
	}

	const { onAdded }: Props = $props();
	let draft = $state(emptyDevice());
	let text = $state('');
	let checked = $state<Checked | null>(null);
	let summary: HTMLElement | null = $state(null);
	const client = useQueryClient();
	const box = $derived(readBox(text));
	const sendable = $derived(box.lines.filter((l) => l.problem === null));
	const now = $derived(JSON.stringify([text, draft]));
	const problems = $derived(checked ? count(checked) : 0);
	const stale = $derived(checked !== null && checked.of !== now);
	const ready = $derived(checked !== null && !stale && problems === 0);

	/**
	 * Count the problems of a check.
	 *
	 * @param c - The check.
	 * @returns Lines with a problem, plus shared and whole-list ones.
	 */
	function count(c: Checked): number {
		const lines = c.lines.filter((l) => l.problem !== null || c.placed.lines.has(l.line));
		return lines.length + Object.keys(c.placed.fields).length + c.placed.other.length;
	}

	/**
	 * Take the box and the fields as they are now, so that an answer is shown against what was
	 * sent, even when the admin types while it is on its way.
	 *
	 * @param checkOnly - Check only, or add.
	 * @returns The request and what it was of.
	 */
	function taken(checkOnly: boolean): Sent {
		const shared = createBody<Omit<DeviceBatchIn, 'devices'>>(SHARED_FIELDS, draft);
		const devices = sendable.map((l) => ({ name: l.name, address: l.address }));
		const body = { ...shared, devices, check_only: checkOnly };
		return { body, of: now, lines: box.lines, sent: sendable };
	}

	/**
	 * Show what a check or a refused add found, and move the keyboard to the summary.
	 *
	 * @param at - What the request was of.
	 * @param named - The API's problems.
	 * @param warnings - Its warnings.
	 */
	async function show(
		at: Sent,
		named: readonly Named[],
		warnings: readonly Named[] = []
	): Promise<void> {
		checked = {
			of: at.of,
			refused: !at.body.check_only,
			lines: at.lines,
			placed: placeProblems(named, at.sent),
			warnings: warnings.map((w) => w.message)
		};
		const n = count(checked);
		announce(
			n ? `${some(n, 'problem')}. Correct them and check again.` : `${at.lines.length} ready.`
		);
		await tick();
		summary?.focus();
	}

	const run = createMutation(() => ({
		mutationFn: async (at: Sent) => unwrap(api.POST('/api/v1/devices/batch', { body: at.body })),
		onSuccess: async (answer: DeviceBatchOut, at: Sent) => {
			if (at.body.check_only) return show(at, answer.problems, answer.warnings);
			for (const key of ['devices', 'catalog']) void client.invalidateQueries({ queryKey: [key] });
			announce(`Added ${some(answer.added, 'device')}.`);
			onAdded(answer);
		},
		onError: async (error: unknown, at: Sent) => {
			const named =
				error instanceof ApiFailure && error.fields.length
					? error.fields
					: [{ field: 'body', message: refusalOf(error, 'device').summary }];
			return show(at, named);
		}
	}));

	/**
	 * Check the list, or say why it can't be sent.
	 */
	function check(): void {
		const at = taken(true);
		if (box.lines.length === 0) {
			void show(at, [{ field: 'body', message: 'Type or paste at least one device.' }]);
		} else if (box.tooMany) {
			const many = `${box.lines.length} devices: at most ${MAX_DEVICES} at once. Split the list.`;
			void show(at, [{ field: 'body', message: many }]);
		} else if (sendable.length === 0) {
			void show(at, []);
		} else {
			run.mutate(at);
		}
	}
</script>

<form
	class="inventory-form"
	aria-label="Add several devices"
	onsubmit={(e) => {
		e.preventDefault();
		if (ready) run.mutate(taken(false));
		else check();
	}}
>
	<div class="bulk">
		<fieldset>
			<legend>Each device gets</legend>
			<div class="grid">
				<DeviceFields
					fields={SHARED_FIELDS}
					bind:draft
					problems={checked?.placed.fields ?? {}}
					notes={{ admin_state: 'vakr’s own state. Ping: ICMP only, no SNMP.' }}
				/>
			</div>
		</fieldset>
		<div class="box">
			<label for="bulk-devices">Devices</label>
			<p id="bulk-devices-note" class="note">
				Name and address, one per line. A tab, a comma or spaces between them; at most {MAX_DEVICES}.
			</p>
			<textarea
				id="bulk-devices"
				rows="14"
				spellcheck="false"
				autocomplete="off"
				aria-describedby="bulk-devices-note"
				placeholder="core-1.example.net, 192.0.2.1&#10;edge-2.example.net, 2001:db8::2"
				bind:value={text}></textarea>
		</div>
	</div>
	{#if checked}
		<div
			class={[
				'notice t-message',
				{ 't-error': problems > 0 && !stale, 't-neutral': problems === 0 || stale }
			]}
			role={problems && !stale ? 'alert' : 'status'}
			tabindex="-1"
			data-testid="bulk-checked"
			bind:this={summary}
		>
			{#if stale}
				<p>The list or a field changed since the check. Check again.</p>
			{:else if problems}
				<p>
					<strong>{checked.refused ? 'Not added.' : 'Not ready.'}</strong>
					{some(problems, 'problem')}. Correct them and check again.
				</p>
			{:else}
				<p>{checked.lines.length} ready to add.</p>
			{/if}
			{#each checked.placed.other as message (message)}<p>{message}</p>{/each}
			{#each checked.warnings as message (message)}<p><strong>Warning:</strong> {message}</p>{/each}
		</div>
		{#if checked.lines.length}
			<div class="card t-panel">
				<table>
					<caption class="sr-only">The devices checked</caption>
					<thead>
						<tr>
							<th scope="col">Line</th><th scope="col">Name</th><th scope="col">Address</th><th
								scope="col"
							>
								Result
							</th>
						</tr>
					</thead>
					<tbody>
						{#each checked.lines as l (l.line)}
							{const found = $derived(
								[l.problem, ...(checked.placed.lines.get(l.line) ?? [])].filter(
									(p): p is string => p !== null
								)
							)}
							<tr>
								<td class="num">{l.line}</td>
								<td>{l.name}</td>
								<td>{l.address}</td>
								<td>
									{#if found.length}<strong>Problem:</strong> {found.join(' ')}{:else}Ready{/if}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	{/if}
	<div class="row">
		<button type="button" onclick={check} disabled={run.isPending}>Check</button>
		{#if ready}
			<button type="submit" class="t-primary" disabled={run.isPending}>
				Add {some(checked?.lines.length ?? 0, 'device')}
			</button>
		{/if}
		<a href="/devices">Cancel</a>
	</div>
</form>

<style>
	.bulk {
		display: grid;
		grid-template-columns: minmax(0, auto) minmax(16rem, 1fr);
		gap: var(--gap);
		align-items: start;
	}
	.box {
		display: grid;
		gap: 0.3rem;
	}
	.box textarea {
		width: 100%;
		box-sizing: border-box;
		font-family: var(--font-mono);
	}
	.note {
		margin: 0;
		font-size: 0.85rem;
		color: var(--ink-muted);
	}
	legend {
		font-weight: 600;
		margin-bottom: 0.5rem;
	}
	@media (max-width: 64rem) {
		.bulk {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
