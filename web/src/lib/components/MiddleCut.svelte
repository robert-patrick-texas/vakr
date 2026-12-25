<!--
@component
A name that is cut in its middle where it has no room, so that both of its ends show (UI-011; Appendix E.62
#14 and #26).

Names of one site often begin the same, and what tells them apart stands at the end:
"depot-building-07-access-sw…tch-0123". The beginning gives way first. Where there is less room still, the end is
cut too. The whole name stays in the title, and a screen reader hears it whole.

Example: `<MiddleCut text={row.name} />`
-->
<script lang="ts">
	/** Letters at the end that give way last; half of a short name. */
	const TAIL = 8;

	interface Props {
		text: string;
	}

	const { text }: Props = $props();
	const letters = $derived([...text]);
	const at = $derived(Math.max(letters.length - TAIL, Math.ceil(letters.length / 2)));
	const head = $derived(letters.slice(0, at).join(''));
	const tail = $derived(letters.slice(at).join(''));
</script>

<!-- The parts are for the eye alone: a screen reader would say a space between them. -->
<span class="cut" title={text}>
	<span class="sr-only">{text}</span>
	<span class="eye" aria-hidden="true">
		<span class="head">{head}</span><span class="tail">{tail}</span>
	</span>
</span>

<style>
	/* As wide as its cell: the parts share that room, and not the width of the name. */
	.cut {
		display: block;
		flex: 1 1 auto;
		min-width: 0;
	}
	/* Selected with its row, the name is copied once. */
	.sr-only {
		user-select: none;
	}
	.eye {
		display: flex;
		white-space: pre;
	}
	.head,
	.tail {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* The beginning gives way alone, until it has room for one letter and its "…". */
	.head {
		flex: 0 1 auto;
		min-width: 0;
	}
	.tail {
		flex: none;
		max-width: calc(100% - 2.2em);
	}
</style>
