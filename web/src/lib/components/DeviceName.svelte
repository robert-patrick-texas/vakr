<!--
@component
A device's name in a list: one line, whole up to about 45 characters (E.59 #4).

The domain that all names on the page share is left out. Where the rest has no room, what does not tell
two devices apart gives way (`MiddleCut`, E.62 #14). The name stays whole in its title and for a
screen reader. On a kiosk display it is plain text (UI-013), and cut a little sooner: the wall's type is
larger, and nobody scrolls it (E.59 #13).

Example: `<DeviceName id={row.device_id} name={row.name} />`
-->
<script lang="ts">
	import { deviceHref } from '#lib/links.ts';
	import { inHalfWidth } from '#lib/state/half-width.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import Link from './Link.svelte';
	import MiddleCut from './MiddleCut.svelte';

	interface Props {
		/** Device UUID. */
		id: string;
		name: string;
	}

	const { id, name }: Props = $props();
	const wall = inKiosk();
	const half = inHalfWidth();
</script>

<span class={['device', { wall, half }]}>
	<Link href={deviceHref(id)}><MiddleCut text={name} /></Link>
</span>

<style>
	/* The link and not the box around it is cut, so that its focus ring is whole. */
	.device > :global(:is(a, span)) {
		display: inline-block;
		max-width: 24em;
		vertical-align: top;
	}
	.wall > :global(span) {
		max-width: 21em;
	}
	/* A section of half the page's width (E.63 #5). */
	.half > :global(:is(a, span)) {
		max-width: 12em;
	}
</style>
