<!--
@component
A device's hardware on its page (ADR-038, META-001, DISC-008): what the device reports beside
what hirdir declares, each difference marked, a stack's members and stack ports as tables, and
the changes (E.46 #64). They are two parts of the page that open, and the first says how many
differences there are (E.58 #3). The system group is in **All facts** (E.55 #18). A missing value
shows "—" and a short reason, never an empty cell. A stack port is named by the interface that
has its ifIndex in the last discovery, for display only, else "ifIndex N" (E.46 #65).
The Vendor row says where the name comes from, in the server's words (E.76).

Example: `<DeviceHardware deviceId={id} zone="America/New_York" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { HardwareView, MissingReason } from '#lib/api/types.ts';
	import { hardwareQuery, newestRead } from '#lib/query/reads.ts';
	import HardwareChanges from './HardwareChanges.svelte';
	import { noteOf, pageState } from '#lib/state/page-state.ts';
	import OpenPart from './OpenPart.svelte';
	import PageStatus from './PageStatus.svelte';
	import StatusBadge from './StatusBadge.svelte';

	interface Props {
		/** The device's UUID. */
		deviceId: string;
		/** The master time zone, for the changes. */
		zone: string;
	}

	/** Each reason in a few words: the words of `vakr.query.labels.REASON_WORDS`. */
	const REASONS: Record<MissingReason, string> = {
		not_read: 'not read yet',
		unsupported: 'not supported',
		read_failed: 'read failed',
		blank: 'left blank',
		not_found: 'not found',
		conflict: 'two maker IDs'
	};

	const { deviceId, zone }: Props = $props();
	const hw = createQuery(() => hardwareQuery(deviceId));

	/**
	 * Say why a value is missing.
	 *
	 * @param reasons - The reasons of a part of the answer.
	 * @param key - The field.
	 * @returns Such as "left blank", or `null` when there is no reason.
	 */
	function why(reasons: Partial<Record<string, MissingReason>>, key: string): string | null {
		const reason = reasons[key];
		return reason ? REASONS[reason] : null;
	}

	/**
	 * Find what hirdir declares otherwise than the device reports.
	 *
	 * @param v - The answer.
	 * @param field - `form`, `vendor`, `model`, `pid`, `serial_number` or `members`; hirdir
	 * declares no `software`.
	 * @param member - The member's switch number, or `null` for the device.
	 * @returns The declared value, or `null` when the two agree or one is missing.
	 */
	function differs(v: HardwareView, field: string, member: number | null): string | null {
		return v.differences.find((d) => d.field === field && d.member === member)?.declared ?? null;
	}

	/**
	 * Say in a few words what the part holds, so that nobody opens it to find nothing.
	 *
	 * @param v - The answer.
	 * @returns Such as `1 difference to hirdir`; the reason where the device gave no model. "No
	 * difference" needs a value on both sides.
	 */
	function summary(v: HardwareView): string {
		const n = v.differences.length;
		if (n > 0)
			return `${n} ${n === 1 ? 'difference' : 'differences'} to ${v.source ?? 'its source'}`;
		const reason = why(v.identity.reasons, 'pid') ?? why(v.model.reasons, 'pid') ?? 'not read yet';
		const model = label(v.model.model_name, v.model.pid) ?? v.identity.pid;
		const compared = rows(v).some(([, seen, , said]) => seen !== null && said !== null);
		const same = v.source && compared ? `, no difference to ${v.source}` : '';
		return `${model ?? `model ${reason}`}${same}`;
	}

	/**
	 * Name a model: its name and its PID, or either alone (E.47).
	 *
	 * @param name - The model's name.
	 * @param pid - Its PID.
	 * @returns Such as `Catalyst 9300 (C9300-48P)`, or `null` with neither.
	 */
	function label(name: string | null, pid: string | null): string | null {
		return name && pid ? `${name} (${pid})` : (name ?? pid);
	}

	/**
	 * The rows that compare the two sides.
	 *
	 * @param v - The answer.
	 * @returns Label, observed value, its reason, declared value, and the field compared.
	 */
	function rows(v: HardwareView) {
		const i = v.identity;
		const seen = v.members.filter((m) => m.role !== 'not_member').length;
		return [
			['Form', v.observed_form, why(v.reasons, 'observed_form'), v.form, 'form'],
			['Vendor', v.maker.name, why(v.maker.reasons, 'name'), v.declared.vendor, 'vendor'],
			[
				'Model',
				label(v.model.model_name, v.model.pid),
				why(v.model.reasons, 'pid'),
				label(v.declared.model_name, v.declared.pid),
				'model'
			],
			['PID', i.pid, why(i.reasons, 'pid'), v.declared.pid, 'pid'],
			[
				'Serial',
				i.serial_number,
				why(i.reasons, 'serial_number'),
				v.declared.serial_number,
				'serial_number'
			],
			['Software', i.software, why(i.reasons, 'software'), null, 'software'],
			[
				'Members',
				v.members.length ? String(seen) : null,
				null,
				v.declared.expected_members?.toString() ?? null,
				'members'
			]
		] as const;
	}
</script>

{#snippet value(text: string | null | undefined, reason: string | null)}
	{#if text !== null && text !== undefined}{text}{:else if reason}<span class="muted">
			— ({reason})
		</span>{:else}—{/if}
{/snippet}

{#snippet mark(declared: string | null)}
	{#if declared !== null}
		<StatusBadge small color="amber" icon="▲" label="Differs" />
	{/if}
{/snippet}

{#if !hw.data}
	<OpenPart title="Hardware" testid="hardware" note={noteOf(pageState(hw), () => '')}>
		<PageStatus state={pageState(hw)} label="Hardware">—</PageStatus>
	</OpenPart>
{:else}
	{const v = $derived(hw.data)}
	<OpenPart title="Hardware" testid="hardware" note={summary(v)}>
		<div class="table-wrap">
			<table class="density-compact" data-testid="hardware-compare">
				<caption class="sr-only">
					What the device reports{v.source ? `, beside ${v.source}` : ''}
				</caption>
				<thead>
					<tr>
						<th scope="col"><span class="sr-only">Value</span></th>
						<th scope="col">Device</th>
						{#if v.source}<th scope="col">{v.source}</th>{/if}
						<th scope="col"><span class="sr-only">Difference</span></th>
					</tr>
				</thead>
				<tbody>
					{#each rows(v) as [label, seen, reason, said, field] (label)}
						{const other = $derived(field ? differs(v, field, null) : null)}
						<tr data-row={label} class={{ differs: other !== null }}>
							<th scope="row">{label}</th>
							<td>
								{@render value(seen, reason)}
								{#if field === 'vendor' && v.maker.note}
									<span class="muted" data-testid="maker-note">{v.maker.note}</span>
								{/if}
							</td>
							{#if v.source}<td>{@render value(said, null)}</td>{/if}
							<td>{@render mark(other)}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>

		{#if v.members.length}
			<div class="table-wrap">
				<table class="density-compact" data-testid="hardware-members">
					<caption>Stack members</caption>
					<thead>
						<tr>
							<th scope="col">Switch</th>
							<th scope="col">Role</th>
							<th scope="col">State</th>
							<th scope="col">Model</th>
							<th scope="col">Serial</th>
							<th scope="col">Active</th>
						</tr>
					</thead>
					<tbody>
						{#each v.members as m (m.switch_number)}
							{const pid = $derived(differs(v, 'pid', m.switch_number))}
							{const serial = $derived(differs(v, 'serial_number', m.switch_number))}
							<tr data-member={m.switch_number}>
								<th scope="row">{m.switch_number}</th>
								<td>{@render value(m.role, why(m.reasons, 'role'))}</td>
								<td>{@render value(m.state, why(m.reasons, 'state'))}</td>
								<td>
									{@render value(m.model, why(m.reasons, 'model'))}
									{#if pid !== null}{@render mark(pid)}
										<span class="muted">({v.source}: {pid})</span>{/if}
								</td>
								<td>
									{@render value(m.serial_number, why(m.reasons, 'serial_number'))}
									{#if serial !== null}{@render mark(serial)}
										<span class="muted">({v.source}: {serial})</span>{/if}
								</td>
								<td>{m.active ? 'Yes' : 'No'}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}

		{#if v.stack_ports.length}
			<div class="table-wrap">
				<table class="density-compact" data-testid="hardware-ports">
					<caption>Stack ports</caption>
					<thead>
						<tr>
							<th scope="col">Switch</th>
							<th scope="col">Port</th>
							<th scope="col">State</th>
						</tr>
					</thead>
					<tbody>
						{#each v.stack_ports as p (p.if_index)}
							<tr data-port={p.if_index}>
								<td>{@render value(p.member?.toString(), why(p.reasons, 'member'))}</td>
								<th scope="row">{p.interface ?? `ifIndex ${p.if_index}`}</th>
								<td>{@render value(p.state, why(p.reasons, 'state'))}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</OpenPart>
	{#key deviceId}
		<HardwareChanges {deviceId} newest={newestRead(v.reads)} {zone} />
	{/key}
{/if}

<style>
	.differs th,
	.differs td {
		background: var(--fill-attention);
	}
	caption {
		text-align: left;
		font-weight: 600;
		padding: 0.6rem 0 0.2rem;
	}
</style>
