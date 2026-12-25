<!--
@component
A port with its device, in one line: `hou-rtr-01 Gi0/0/0` (UI-011; Appendix E.62 #14, E.63 #16).

The device's name is written as in every list: without the domain that all names on the page share, and cut
where it is like the others. The port is never cut.

Example: `<PortLabel device={r.ref.device} port={r.ref.name} />`
-->
<script lang="ts">
	import MiddleCut from './MiddleCut.svelte';

	interface Props {
		device: string;
		port: string;
	}

	const { device, port }: Props = $props();
</script>

<span class="port"><MiddleCut text={device} /><span>{port}</span></span>

<style>
	.port {
		display: inline-flex;
		gap: 0.35em;
		max-width: 100%;
		vertical-align: top;
	}
	.port > :last-child {
		flex: none;
		white-space: nowrap;
	}
</style>
