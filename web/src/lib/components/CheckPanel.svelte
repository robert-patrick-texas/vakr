<!--
@component
The check on demand on the page of a device: one ping and one SNMP read from one collector or from
every one (MPOS-011, ADR-042; Appendix E.85).

It stands in the box of a device's collectors, for operators and admins.

Example: `<CheckPanel deviceId={id} positions={d.row.positions} />`
-->
<script lang="ts">
	import { canSetState } from '#lib/api/session.svelte.ts';
	import type { DeviceAnswer } from '#lib/api/types.ts';
	import CheckNow from './CheckNow.svelte';

	interface Props {
		/** The device's UUID. */
		deviceId: string;
		/** The collectors that can be asked. */
		positions: DeviceAnswer['row']['positions'];
	}

	const { deviceId, positions }: Props = $props();
	const collectors = $derived(positions.map((p) => ({ id: p.collector_id, name: p.position })));
</script>

{#if canSetState()}
	{#key deviceId}<CheckNow devices={[deviceId]} {collectors} />{/key}
{/if}
