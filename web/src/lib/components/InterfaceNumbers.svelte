<!--
@component
The numbers of all graphs of an interface in one table, with the quality markers, the notes and
the exports once (12.6, 12.8, UI-010, API-012; Appendix E.58 #10).

It reads the same answers as the graphs (TanStack shares them).

Example: `<InterfaceNumbers interfaceId={id} params={{ range: '24h' }} graphs={GRAPHS} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { GraphKind } from '#lib/api/types.ts';
	import GraphDetails, { type GraphNumbers } from '#lib/charts/GraphDetails.svelte';
	import { interfaceExportHref } from '#lib/links.ts';
	import { interfaceGraphQuery, type GraphParams } from '#lib/query/reads-history.ts';
	import { noteOf, pageState } from '#lib/state/page-state.ts';

	interface Props {
		interfaceId: string;
		params: GraphParams;
		/** Kind and title of each graph on the page. */
		graphs: readonly (readonly [GraphKind, string])[];
	}

	const { interfaceId, params, graphs }: Props = $props();
	// The page's list of graphs is fixed, so each has its query for good.
	// svelte-ignore state_referenced_locally
	const reads = graphs.map(([kind, title]) => ({
		kind,
		title,
		query: createQuery(() => interfaceGraphQuery(interfaceId, kind, params))
	}));
	const numbers = $derived(
		reads.flatMap(({ kind, title, query }): GraphNumbers[] => {
			const view = query.data;
			if (!view?.available) return [];
			const exports = (['csv', 'json'] as const).map((format) => ({
				label: format.toUpperCase(),
				href: interfaceExportHref(interfaceId, kind, format, params)
			}));
			return [{ key: kind, title, exports, ...view }];
		})
	);
	/** Each graph that has no numbers here, and why: a failed read is not an empty one (E.58 #3). */
	const missing = $derived(
		reads.flatMap(({ kind, title, query }) => {
			const said = noteOf(pageState(query), (view) =>
				view.available ? '' : `not available, ${view.reason ?? 'no telemetry'}`
			);
			return said ? [{ kind, says: `${title}: ${said}.` }] : [];
		})
	);
</script>

<p class="note">
	Inbound is a solid line and outbound a dashed one. In a long window each line is the average of a
	step of time, and the thin line above it is the highest value in that step. Shaded stretches are
	quality markers; a break in a line is missing data, never zero.
</p>
{#each missing as m (m.kind)}
	<p class="note" data-testid="no-numbers">{m.says}</p>
{/each}
<GraphDetails graphs={numbers} />

<style>
	.note {
		margin: 0.3rem 0;
		font-size: 0.87rem;
	}
</style>
