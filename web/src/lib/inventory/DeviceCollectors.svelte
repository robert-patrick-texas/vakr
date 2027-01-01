<!--
@component
The box **Collectors** on the page of a device: which collector polls it, and how (MPOS-009, ADR-042;
Appendix E.88).

Closed, it says what each collector does. What is inside (`CollectorRows`) loads when a person opens it,
so the page that everybody reads loads little more script (E.82). A node with one collector has no choice to
show, and its box holds the check alone.

Example: `<DeviceCollectors deviceId={id} positions={d.row.positions} />`
-->
<script lang="ts">
	import { canSetState } from '#lib/api/session.svelte.ts';
	import type { DeviceAnswer } from '#lib/api/types.ts';
	import OpenPart from '#lib/components/OpenPart.svelte';
	import { MODE_LABELS } from '#lib/format/collector-modes.ts';
	import { whenVisible } from '#lib/query/reads-history.ts';

	interface Props {
		/** The device's UUID. */
		deviceId: string;
		/** Each collector's verdict and the choice for it, in position order. */
		positions: DeviceAnswer['row']['positions'];
	}

	const { deviceId, positions }: Props = $props();
	/** Whether the box was open once. */
	let opened = $state(false);
	const several = $derived(positions.length > 1);
	const note = $derived(
		several ? positions.map((p) => `${p.position}: ${MODE_LABELS[p.mode]}`).join(', ') : null
	);
</script>

{#if several || canSetState()}
	<OpenPart title="Collectors" {note} testid="device-collectors">
		<div {@attach (inside) => whenVisible(inside, () => (opened = true))}>
			{#if opened}
				{#await import('./CollectorRows.svelte')}
					<p class="muted">Loading…</p>
				{:then { default: CollectorRows }}
					<CollectorRows {deviceId} {positions} />
				{:catch}
					<p class="notice t-message t-attention" role="alert">
						Load failed: the collectors. Load the page again.
					</p>
				{/await}
			{:else}
				<p class="muted">Loads when shown</p>
			{/if}
		</div>
	</OpenPart>
{/if}
