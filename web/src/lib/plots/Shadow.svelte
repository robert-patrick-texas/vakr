<!--
@component
Where a device usually stands, and how it came to where it is now (Appendix E.63 #17; E.60 #6).

A dashed ring stands at the usual delay. A shadow is a wedge from there to the mark; a trail is the
path of the last hours, the newest points the darkest. The server gives a path only to the devices that the admin's
settings choose.

Example: `<Shadow position={p} mode="shadow" {centre} {radius} {angle} {scale} collector={0} />`
-->
<svelte:options namespace="svg" />

<script lang="ts">
	import type { DelayPosition } from '#lib/api/types.ts';
	import { placed } from './marks.ts';
	import { pointsText, polar, type DelayScale } from './scale.ts';

	interface Props {
		position: DelayPosition;
		mode: 'shadow' | 'trail' | 'off';
		centre: number;
		radius: number;
		angle: number;
		scale: DelayScale;
		collector: number;
	}

	const { position: p, mode, centre, radius, angle, scale, collector }: Props = $props();
	const now = $derived(placed(p));
	const at = $derived((ms: number, aside = 0) =>
		polar(centre, scale.share(ms) * radius, angle, aside)
	);
	const path = $derived((p.path ?? []).flatMap((s) => (s.delay_ms === null ? [] : [s.delay_ms])));
	const usual = $derived(p.usual_delay_ms);
</script>

{#if mode !== 'off' && p.path && usual !== null && now !== null}
	{const [x, y] = $derived(at(usual))}
	<g class="c{collector % 3}" aria-hidden="true" data-shadow={mode}>
		{#if mode === 'shadow'}
			<polygon
				class="wedge"
				points={pointsText([at(usual, 1), at(now, 5), at(now, -5), at(usual, -1)])}
			/>
		{:else}
			{#each path as ms, i (i)}
				{const [px, py] = $derived(at(ms, ((i % 5) - 2) * 1.2))}
				<circle class="step" cx={px} cy={py} r="2.4" opacity={0.15 + (0.6 * i) / path.length} />
			{/each}
		{/if}
		<circle class="usual" cx={x} cy={y} r="5" />
	</g>
{/if}

<style>
	.c0 {
		--mark: var(--series-latency-1);
	}
	.c1 {
		--mark: var(--series-latency-2);
	}
	.c2 {
		--mark: var(--series-4);
	}
	.wedge {
		fill: var(--mark);
		opacity: 0.35;
	}
	.step {
		fill: var(--mark);
	}
	.usual {
		fill: none;
		stroke: var(--mark);
		stroke-width: 1.5;
		stroke-dasharray: 2 2;
	}
</style>
