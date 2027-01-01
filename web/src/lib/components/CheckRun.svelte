<!--
@component
One request for a check: asked when it is made, followed to its end, and what each collector got
(MPOS-011, E.85).

There is a row for each device and collector. A check that has not ended, or that failed as a whole,
has one row with its state in words. A collector that gave no answer has the reason across the
columns, because it says nothing of the device.

Example: `<CheckRun devices={[id]} collector={null} many={false} onEnd={free} />`
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import type { CheckAnswer, OperationOut } from '#lib/api/types.ts';
	import { age } from '#lib/format/time.ts';
	import { deviceHref } from '#lib/links.ts';
	import { checkText, halfText } from '#lib/operations/check-words.ts';
	import { Checks } from '#lib/operations/checks.svelte.ts';

	interface Props {
		/** The devices to check. */
		devices: readonly string[];
		/** The one collector to check from; null for every one. */
		collector: string | null;
		/** Name the device of each row. */
		many: boolean;
		/** Called once, when every check has ended or the request was refused. */
		onEnd: () => void;
	}

	const { devices, collector, many, onEnd }: Props = $props();
	const checks = new Checks(
		untrack(() => devices),
		untrack(() => collector),
		() => onEnd()
	);

	/**
	 * Say what a device gave of itself.
	 *
	 * @param snmp - The SNMP read, which may have no answer.
	 * @returns Its name, uptime, description and maker's number, as far as it gave them.
	 */
	function said(snmp: CheckAnswer['snmp']): string {
		if (!snmp) return '—';
		const up = snmp.uptime_ticks == null ? null : `up ${age(snmp.uptime_ticks / 100)}`;
		const parts = [snmp.name, up, snmp.description, snmp.object_id].filter(Boolean);
		return parts.join(', ') || '—';
	}
</script>

{#snippet device(op: OperationOut)}
	{#if many}
		<th scope="row"><a href={deviceHref(op.device_id)}>{op.device_name ?? op.device_id}</a></th>
	{/if}
{/snippet}

{#if checks.refusal}
	<p class="notice t-message t-attention" role="alert">{checks.refusal}</p>
{/if}
{#if checks.ops.length}
	<div class="table-wrap">
		<table class="density-compact" data-testid="check-answers">
			<caption class="sr-only">What each collector got</caption>
			<thead>
				<tr>
					{#if many}<th scope="col">Device</th>{/if}
					<th scope="col">Collector</th>
					<th scope="col">Ping</th>
					<th scope="col">SNMP</th>
					<th scope="col">The device says</th>
				</tr>
			</thead>
			<tbody>
				{#each checks.ops as op (op.id)}
					{#each op.answer as a (a.collector_id)}
						<tr data-state={op.state} data-collector={a.position}>
							{@render device(op)}
							<td>{a.position}</td>
							{#if a.error !== null}
								<td colspan="3">No answer of this collector: {a.error}</td>
							{:else}
								<td>{halfText(a.ping)}</td>
								<td>{halfText(a.snmp)}</td>
								<td class="said">{said(a.snmp)}</td>
							{/if}
						</tr>
					{:else}
						<tr data-state={op.state}>
							{@render device(op)}
							<td colspan="4">{checkText(op)}</td>
						</tr>
					{/each}
				{/each}
			</tbody>
		</table>
	</div>
{/if}

<style>
	td,
	th {
		vertical-align: top;
		white-space: normal;
	}
	th[scope='row'] {
		min-width: 10rem;
	}
	.said {
		overflow-wrap: anywhere;
	}
	.table-wrap {
		margin-top: 0.4rem;
	}
</style>
