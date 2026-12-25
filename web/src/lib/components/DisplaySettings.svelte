<!--
@component
The admin's two settings for the plots of latency: which moves count, and the most shadows (SEC-006,
SEC-018, DB-003; Appendix E.60 #19, E.63 #25).

A line that is usually at 33 ms and moves to 38 ms is no large move. A network that tolerates such
moves leaves them out, and one that does not can count them. A save rests on the version that the page read. When
another admin saved in between, nothing changes, and the page shows the newer settings.

Example: `<DisplaySettings />`
-->
<script lang="ts">
	import { createMutation, createQuery, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import { ApiFailure, describeFailure } from '#lib/api/errors.ts';
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { DisplayOut, Moves, Shadows } from '#lib/api/types.ts';
	import { formatZoned } from '#lib/format/time.ts';
	import { displayQuery } from '#lib/query/reads-sections.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from './PageStatus.svelte';
	import ViewSwitch from './ViewSwitch.svelte';

	const MOVES = [
		['large', 'Large only'],
		['10ms', '10 ms and more'],
		['5ms', '5 ms and more']
	] as const satisfies readonly (readonly [Moves, string])[];
	const SHADOWS = [
		['5', '5'],
		['12', '12'],
		['all', 'All']
	] as const satisfies readonly (readonly [Shadows, string])[];
	const client = useQueryClient();
	const settings = createQuery(() => displayQuery());
	const shown = $derived(pageState(settings));
	let outcome = $state<string | null>(null);

	const save = createMutation(() => ({
		mutationFn: (change: { moves?: Moves; shadows?: Shadows }) => {
			const body = { ...change, version: settings.data?.version ?? 1 };
			return unwrap(api.PATCH('/api/v1/settings/display', { body }));
		},
		onSuccess: (saved: DisplayOut) => {
			client.setQueryData(displayQuery().queryKey, saved);
			void client.invalidateQueries({ queryKey: ['latency'] });
			outcome = 'Saved. Every plot of latency follows it at its next refresh.';
			announce(outcome);
		},
		onError: (error: unknown) => {
			const late = error instanceof ApiFailure && error.kind === 'conflict';
			outcome = late
				? 'Not saved: another admin changed these settings. They are shown now; choose again.'
				: `Not saved: ${describeFailure(error).detail}`;
			announce(outcome);
			if (late) void settings.refetch();
		}
	}));
</script>

<section aria-labelledby="display-h" data-testid="display-settings">
	<h2 id="display-h">Plots of latency</h2>
	<PageStatus state={shown} label="Settings">
		{#snippet children(d)}
			<p>
				A move is large when a delay that is usually under 3 ms goes above 5 ms, or any other to
				more than double its usual. Half the usual or less, from 10 ms up, is large too.
			</p>
			<div class="line">
				<ViewSwitch
					label="Moves that count"
					choices={MOVES}
					value={d.moves}
					onChoose={(moves) => save.mutate({ moves })}
				/>
				<ViewSwitch
					label="Most shadows for each collector"
					choices={SHADOWS}
					value={d.shadows}
					onChoose={(shadows) => save.mutate({ shadows })}
				/>
			</div>
			<p class="muted">
				{d.updated_at
					? `Changed ${formatZoned(d.updated_at, masterZone())}.`
					: 'These are the values that vakr came with.'}
			</p>
		{/snippet}
	</PageStatus>
	{#if outcome}<p role="status" data-testid="display-outcome">{outcome}</p>{/if}
</section>

<style>
	.line {
		display: flex;
		flex-wrap: wrap;
		gap: 0.4rem 2rem;
	}
	p {
		max-width: 46rem;
		margin: 0.4rem 0;
	}
</style>
