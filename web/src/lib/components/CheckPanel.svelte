<!--
@component
The check on demand: one ping and one SNMP read from one collector or from every one (MPOS-011,
ADR-042; Appendix E.83).

It stands in the box of a device's collectors. It shows nothing yet.

Example: `<CheckPanel deviceId={id} positions={d.row.positions} />`
-->
<script lang="ts">
	import type { DeviceAnswer } from '#lib/api/types.ts';

	interface Props {
		/** The device's UUID. */
		deviceId: string;
		/** The collectors that can be asked. */
		positions: DeviceAnswer['row']['positions'];
	}

	const { deviceId, positions }: Props = $props();
</script>

<div
	hidden
	data-testid="check-panel"
	data-device={deviceId}
	data-collectors={positions.length}
></div>
