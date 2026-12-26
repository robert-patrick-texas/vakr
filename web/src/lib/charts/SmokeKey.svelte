<!--
@component
What the marks of the drawing "Smoke" mean: the four steps of a loss, no answer, and the smoke (WEB-T09;
Appendix E.71).

Each step has the colour of its stroke and, beside it, the tick that stands on the foot of the graph, so
nobody needs the colour. A screen reader hears the values of each poll and not this key.

Example: `<SmokeKey probes medians={false} />`
-->
<script lang="ts">
	import { NO_ANSWER, STEP_NAMES } from './smoke.ts';
	import { BAND_SHADE, SHADE, TICKS } from './smoke-options.ts';

	interface Props {
		/** A graph has the probes of each poll. */
		probes: boolean;
		/** A graph has the band of medians: its window is long. */
		medians: boolean;
	}

	const { probes, medians }: Props = $props();
</script>

<ul aria-hidden="true" data-testid="smoke-key">
	{#each STEP_NAMES as name, step (name)}
		<li>
			<svg width="18" height="14">
				{#if step === NO_ANSWER}
					<rect class="none" x="3" y="0" width="12" height={TICKS[step]} />
				{:else}
					<rect class="s{step}" x="0" y="5" width={step === 0 ? 18 : 12} height="3" />
					<rect class="s{step}" x="14" y={14 - (TICKS[step] ?? 0)} width="4" height={TICKS[step]} />
				{/if}
			</svg>{name}
		</li>
	{/each}
	{#if probes}
		<li>
			<svg width="18" height="14">
				<rect class="smoke" y="1" width="18" height="12" opacity={SHADE} />
				<rect class="smoke" y="4" width="18" height="6" opacity={SHADE} />
			</svg>the probes
		</li>
	{/if}
	{#if medians}
		<li>
			<svg width="18" height="14">
				<rect class="smoke" y="2" width="18" height="10" opacity={BAND_SHADE} />
			</svg>range of medians
		</li>
	{/if}
</ul>

<style>
	ul {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.7rem;
		margin: 0;
		padding: 0;
		list-style: none;
		color: var(--ink-secondary);
		font-size: 0.8rem;
		line-height: 1.5rem;
	}
	li {
		white-space: nowrap;
	}
	svg {
		margin-right: 0.25rem;
		vertical-align: -2px;
	}
	.s0 {
		fill: var(--loss-scale-1);
	}
	.s1 {
		fill: var(--loss-scale-2);
	}
	.s2 {
		fill: var(--loss-scale-3);
	}
	.s3 {
		fill: var(--loss-scale-4);
	}
	.none {
		fill: var(--edge-error);
	}
	.smoke {
		fill: var(--smoke);
	}
</style>
