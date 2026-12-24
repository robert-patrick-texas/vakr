<!--
@component
An interface's identity, circuit metadata, addressing, and current values (UI-002, 12.5).

Identity is the persistent UUID; `ifIndex` is shown as the currently
observed index only (it is never identity). Speeds, the capacity override,
and the circuit's rates are shown with their units; a missing value is a
dash with no zero implied. They are two parts of the page that open (E.58 #10).

Example: `<InterfaceFacts detail={answer} />`
-->
<script lang="ts">
	import type { InterfaceDetail } from '#lib/api/types.ts';
	import { circuitType, circuitRates, megabits } from '#lib/format/circuits.ts';
	import { TIERS } from '#lib/format/tiers.ts';
	import { discardsOf } from '#lib/format/discards.ts';
	import { bitRate } from '#lib/format/units.ts';
	import CapacityText from './CapacityText.svelte';
	import OpenPart from './OpenPart.svelte';
	import OverCapacity from './OverCapacity.svelte';
	import ReadingText from './ReadingText.svelte';

	interface Props {
		detail: InterfaceDetail;
	}

	const { detail }: Props = $props();
	const i = $derived(detail.interface);
	const c = $derived(detail.current?.current ?? null);
	const discards = $derived(c && discardsOf(c));
	const dash = (v: string | number | null | undefined) =>
		v === null || v === undefined || v === '' ? '—' : String(v);
</script>

<OpenPart title="Identity and circuit" note={i.id}>
	<dl class="facts" data-testid="identity">
		<dt>UUID</dt>
		<dd class="mono wrap">{i.id}</dd>
		<dt>ifName / ifDescr</dt>
		<dd>{dash(i.if_name)} / {dash(i.if_descr)}</dd>
		<dt>ifAlias</dt>
		<dd>{dash(i.if_alias)}</dd>
		<dt>ifIndex (now)</dt>
		<dd>{dash(i.if_index)}</dd>
		<dt>ifType</dt>
		<dd>{dash(i.if_type)}</dd>
		<dt>Lifecycle</dt>
		<dd>{i.lifecycle}</dd>
		<dt>Interest</dt>
		<dd>{TIERS[i.interest]}</dd>
		<dt>Sticky</dt>
		<dd>{i.sticky ? 'sticky' : 'not sticky'}</dd>
		<dt>Carrier / circuit</dt>
		<dd>{dash(i.carrier)} / {dash(i.carrier_circuit_id)}</dd>
		<dt>Enterprise circuit ID</dt>
		<dd>{dash(i.enterprise_circuit_id)}</dd>
		<dt>Circuit type</dt>
		<dd>{circuitType(i.circuit_type)}</dd>
		<dt>Circuit rate</dt>
		<dd>{circuitRates(i.down_mbps, i.up_mbps, i.port_mbps)}</dd>
		<dt>Circuit port speed</dt>
		<dd>{megabits(i.port_mbps)}</dd>
		<dt>ifSpeed / ifHighSpeed</dt>
		<dd>
			{bitRate(i.if_speed)} / {i.if_high_speed === null ? '—' : bitRate(i.if_high_speed * 1e6)}
		</dd>
		<dt>Capacity override</dt>
		<dd>{bitRate(i.capacity_override_bps)}</dd>
		<dt>Addresses</dt>
		<dd class="mono">{i.addresses.join(', ') || '—'}</dd>
		<dt>MAC</dt>
		<dd class="mono">{dash(i.mac)}</dd>
		<dt>Managed by</dt>
		<dd>{i.managed_by}</dd>
		<dt>Comment</dt>
		<dd>{dash(i.comment)}</dd>
	</dl>
</OpenPart>
<OpenPart title="Current values" note="from {detail.position}">
	{#if c === null}
		<p class="muted">
			No current values: <ReadingText reading={detail.telemetry} />
		</p>
	{:else}
		<dl class="facts" data-testid="current-values">
			<dt>State</dt>
			<dd>{c.link.word}{c.link.reason ? ` (${c.link.reason})` : ''}</dd>
			<dt>Admin / oper</dt>
			<dd><ReadingText reading={c.state} /></dd>
			<dt>In / out</dt>
			<dd><ReadingText reading={c.in_rate} /> / <ReadingText reading={c.out_rate} /></dd>
			<dt>Utilization in / out</dt>
			<dd>
				<ReadingText reading={c.in_util} /> / <ReadingText reading={c.out_util} />
				<OverCapacity use={[c.in_util.value, c.out_util.value]} />
			</dd>
			<dt>Packets in / out</dt>
			<dd><ReadingText reading={c.in_pps} /> / <ReadingText reading={c.out_pps} /></dd>
			<dt>Errors</dt>
			<dd><ReadingText reading={c.errors} /></dd>
			{#if discards}
				<dt>Dropped packets</dt>
				<dd><ReadingText reading={discards} /></dd>
			{/if}
			<dt>Capacity</dt>
			<dd><CapacityText current={c} /></dd>
			<dt>Age</dt>
			<dd><ReadingText reading={c.age} /></dd>
		</dl>
	{/if}
</OpenPart>

<style>
	.wrap {
		overflow-wrap: anywhere;
	}
</style>
