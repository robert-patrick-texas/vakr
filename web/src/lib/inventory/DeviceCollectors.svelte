<!--
@component
Which collector polls a device, and how: On, Ping only or Off (MPOS-009, ADR-042; Appendix E.88).

Each collector has a row: what it sees now, and the choice beside it. So a person sees that West
answers before they turn East off. An operator or an admin sets one collector at a time, and the other one
stays as it is. For a device of `inventory.toml` the file decides, and the row says so. vakr refuses
Off at every collector. A node with one collector has no choice to show. A choice that is not
saved asks before the page is left (E.63 #30). The check on demand has its place in this box (`CheckPanel`).

Example: `<DeviceCollectors deviceId={id} positions={d.row.positions} />`
-->
<script lang="ts">
	import { createMutation, createQuery, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { focusOn } from '#lib/a11y/focus.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import { canSetState, masterZone } from '#lib/api/session.svelte.ts';
	import type { BulkOut, CollectorMode, DeviceAnswer } from '#lib/api/types.ts';
	import CheckPanel from '#lib/components/CheckPanel.svelte';
	import OpenPart from '#lib/components/OpenPart.svelte';
	import ReadingText from '#lib/components/ReadingText.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { MODE_CHOICES, MODE_LABELS } from '#lib/format/collector-modes.ts';
	import { sinceWords } from '#lib/format/since.ts';
	import { deviceRecordQuery } from '#lib/query/reads-inventory.ts';
	import { scrollRegion } from '#lib/state/kiosk-context.ts';
	import { guardUnsaved } from '#lib/state/unsaved.ts';
	import { refusalOf } from './edit-forms.ts';

	type Position = DeviceAnswer['row']['positions'][number];

	interface Props {
		/** The device's UUID. */
		deviceId: string;
		/** Each collector's verdict and the choice for it, in position order. */
		positions: DeviceAnswer['row']['positions'];
	}

	const { deviceId, positions }: Props = $props();
	const client = useQueryClient();
	/** The page's head reads the same record, so this asks nothing more. */
	const record = createQuery(() => deviceRecordQuery(deviceId));
	/** A mode that a person picked and did not save, by collector. */
	let picked = $state<Record<string, CollectorMode>>({});
	let outcome = $state<string | null>(null);
	let refused = $state<string | null>(null);

	const several = $derived(positions.length > 1);
	const note = $derived(
		several ? positions.map((p) => `${p.position}: ${MODE_LABELS[p.mode]}`).join(', ') : null
	);
	const filed = $derived(record.data?.managed_by === 'file');
	const settable = $derived(
		several && canSetState() && !!record.data && !filed && record.data.admin_state !== 'retired'
	);
	const open = (p: Position) => (picked[p.collector_id] ?? p.mode) !== p.mode;

	const save = createMutation(() => ({
		mutationFn: ({ at, mode }: { at: Position; mode: CollectorMode }) =>
			unwrap(
				api.POST('/api/v1/devices/collector', {
					body: { devices: [deviceId], collector: at.collector_id, mode }
				})
			),
		onSuccess: async (a: BulkOut, { at, mode }) => {
			const label = MODE_LABELS[mode];
			refused = null;
			outcome = a.changed.length
				? `Set ${at.position} to ${label}.`
				: `It was ${label} at ${at.position} already.`;
			announce(outcome);
			void focusOn('device-collectors-status');
			// The row shows the new choice once the page has read it, and never the old one between.
			await Promise.all(
				['device', 'devices', 'device-record'].map((key) =>
					client.invalidateQueries({ queryKey: [key] })
				)
			);
			picked = Object.fromEntries(
				Object.entries(picked).filter(([collector]) => collector !== at.collector_id)
			);
		},
		onError: (error: unknown) => {
			const r = refusalOf(error, 'device');
			const why = Object.values(r.fields);
			refused = why.length ? why.join(' ') : r.summary;
			outcome = null;
			announce(`Not saved. ${refused}`);
			void focusOn('device-collectors-refused');
		}
	}));
	guardUnsaved(() => !save.isPending && positions.some(open));
</script>

{#if several || canSetState()}
	<OpenPart title="Collectors" {note} testid="device-collectors">
		<div class="table-wrap" {...scrollRegion(!settable, 'Collectors')}>
			<table>
				<thead>
					<tr>
						<th scope="col">Collector</th>
						<th scope="col">Sees now</th>
						{#if several}<th scope="col">Polls</th>{/if}
					</tr>
				</thead>
				<tbody>
					{#each positions as p (p.collector_id)}
						<tr data-testid="collector-row" data-position={p.position}>
							<th scope="row">{p.position}</th>
							<td>
								<StatusBadge
									small
									color={p.status.color}
									icon={p.status.icon}
									label={p.status.label}
								/>
								(<ReadingText reading={p.age} compact />)
							</td>
							{#if several}
								<td>
									{#if settable}
										<form
											class="row"
											onsubmit={(e) => {
												e.preventDefault();
												save.mutate({ at: p, mode: picked[p.collector_id] ?? p.mode });
											}}
										>
											<select
												aria-label="How {p.position} polls it"
												bind:value={
													() => picked[p.collector_id] ?? p.mode,
													(mode) => (picked[p.collector_id] = mode)
												}
											>
												{#each MODE_CHOICES as [value, label] (value)}
													<option {value}>{label}</option>
												{/each}
											</select>
											<button
												type="submit"
												aria-label="Save {p.position}"
												disabled={!open(p) || save.isPending}
											>
												Save
											</button>
										</form>
									{:else}
										{MODE_LABELS[p.mode]}
									{/if}
									{#if p.since}
										<span class="muted">{sinceWords(p.since, masterZone(), new Date())}</span>
									{/if}
								</td>
							{/if}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if several && filed}
			<p class="muted note" data-testid="collectors-filed">
				{record.data?.managed_by_source} decides how each collector polls this device.
			</p>
		{:else if settable}
			<p class="muted note">On sends ping and SNMP. Ping only sends no SNMP. Off sends nothing.</p>
		{/if}
		<p id="device-collectors-status" role="status" tabindex="-1">{outcome ?? ''}</p>
		{#if refused}
			<div
				id="device-collectors-refused"
				class="notice t-message t-error"
				role="alert"
				tabindex="-1"
			>
				<strong>Not saved.</strong>
				{refused}
			</div>
		{/if}
		<CheckPanel {deviceId} {positions} />
	</OpenPart>
{/if}

<style>
	table {
		width: auto;
	}
	td,
	th {
		padding-right: 1.2rem;
		vertical-align: middle;
	}
	form {
		display: inline-flex;
	}
	.note {
		font-size: 0.85rem;
		margin: 0.3rem 0;
	}
</style>
