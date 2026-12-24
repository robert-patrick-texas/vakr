<!--
@component
The two patterns that tell a state without its colour: crossed for "no answer", hatched for "not
measured" (WEB-T09; Appendix E.58 #4, #6).

A drawing fills a shape with `url(#{id}-none)` or `url(#{id}-unmeasured)`. Percent and pixels meet
in those drawings, and a pattern in user space keeps its shape.

Example: `<StatePatterns {id} />`
-->
<script lang="ts">
	interface Props {
		/** Makes the patterns' IDs the drawing's own. */
		id: string;
	}

	const { id }: Props = $props();
</script>

<svg aria-hidden="true" width="0" height="0">
	<defs>
		<pattern id="{id}-none" width="6" height="6" patternUnits="userSpaceOnUse">
			<rect class="lost" width="6" height="6" />
			<path class="cross" d="M0 0L6 6M6 0L0 6" />
		</pattern>
		<pattern id="{id}-unmeasured" width="6" height="6" patternUnits="userSpaceOnUse">
			<rect class="blank" width="6" height="6" />
			<path class="hatch" d="M-1 1L1 -1M0 6L6 0M5 7L7 5" />
		</pattern>
	</defs>
</svg>

<style>
	svg {
		position: absolute;
	}
	.lost {
		fill: var(--edge-error);
	}
	.blank {
		fill: var(--surface);
	}
	.cross {
		stroke: var(--surface);
		stroke-width: 1.4;
	}
	.hatch {
		stroke: var(--ink-muted);
		stroke-width: 1.2;
	}
</style>
