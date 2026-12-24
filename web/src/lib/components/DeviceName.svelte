<!--
@component
A device's name in a list: one line, whole up to about 45 characters (E.59 #4).

A longer name is cut with "…" on screen, and stays whole in its title and for a
screen reader. On a kiosk display it is plain text (UI-013).

Example: `<DeviceName id={row.device_id} name={row.name} />`
-->
<script lang="ts">
	import { deviceHref } from '#lib/links.ts';
	import Link from './Link.svelte';

	interface Props {
		/** Device UUID. */
		id: string;
		name: string;
	}

	const { id, name }: Props = $props();
</script>

<span class="device" title={name}><Link href={deviceHref(id)}>{name}</Link></span>

<style>
	/* The link and not the box around it is cut, so that its focus ring is whole. */
	.device :global(:is(a, span)) {
		display: inline-block;
		max-width: 24em;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		vertical-align: top;
	}
</style>
