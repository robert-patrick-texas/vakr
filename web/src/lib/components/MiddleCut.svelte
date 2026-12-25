<!--
@component
A name in a narrow place, cut where it does not tell two of them apart (UI-011; Appendix E.62 #14 and #26).

The domain that all the names on the page share is left out: it tells nothing here, and in one column every row
reads alike. Where the rest has no room, the part that is like other names gives way to "…", in the middle or
at the end: "hou-dc1-distri…witch-01". The letters by which the name differs from the others on the page are
never cut. The whole name stays in the title, and a screen reader hears it whole.

Example: `<MiddleCut text={row.name} />`
-->
<script lang="ts">
	import { shownNames, type NameKind } from '#lib/state/names-shown.svelte.ts';

	interface Props {
		text: string;
		/** What it is the name of. */
		of?: NameKind;
	}

	const { text, of = 'device' }: Props = $props();
	const parts = $derived(shownNames[of].partsOf(text));
	const whole = $derived(parts.middle === '' && parts.domain === '');

	$effect(() => shownNames[of].note(text));
</script>

<span class="cut" title={text}>
	{#if whole}{text}{:else}
		<!-- The parts are for the eye alone: a screen reader would say a space between them. -->
		<span class="sr-only">{text}</span>
		<span class="eye" aria-hidden="true">
			{#if parts.front}<span class="kept">{parts.front}</span>{/if}
			{#if parts.middle}<span class="middle">{parts.middle}</span>{/if}
			{#if parts.end}<span class="kept">{parts.end}</span>{/if}
		</span>
	{/if}
</span>

<style>
	.cut {
		display: block;
		flex: 1 1 auto;
		min-width: 0;
		white-space: nowrap;
	}
	/* Selected with its row, the name is copied once. */
	.sr-only {
		user-select: none;
	}
	.eye {
		display: flex;
		overflow: hidden;
	}
	/* A space at the end of a part is a letter as any other. */
	.eye > * {
		white-space: pre;
	}
	.kept {
		flex: none;
	}
	/* Room for a letter and its "…" is left, so that no letter goes away without a sign. */
	.middle {
		flex: 0 1 auto;
		min-width: 1.6em;
		overflow: hidden;
		text-overflow: ellipsis;
	}
</style>
