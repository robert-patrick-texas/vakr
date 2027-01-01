<!--
@component
Which collector polls a device, and how: On, Ping only or Off (MPOS-009, ADR-042; Appendix E.83).

Each position of the device's row has the choice (`mode`, `since`) beside what that collector sees
now. Nothing shows the choice yet. The check on demand has its place in this box.

Example: `<DeviceCollectors deviceId={id} positions={d.row.positions} />`
-->
<script lang="ts">
	import type { DeviceAnswer } from '#lib/api/types.ts';
	import CheckPanel from '#lib/components/CheckPanel.svelte';

	interface Props {
		/** The device's UUID. */
		deviceId: string;
		/** Each collector's verdict and the choice for it, in position order. */
		positions: DeviceAnswer['row']['positions'];
	}

	const { deviceId, positions }: Props = $props();
</script>

<CheckPanel {deviceId} {positions} />
