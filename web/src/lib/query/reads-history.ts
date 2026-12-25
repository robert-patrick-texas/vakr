/**
 * Query options for history graphs: traffic, packets, errors, utilization, state, latency
 * (12.6, API-006; ADR-035 decision 6).
 *
 * Every graph read is bounded by the API (a range of at most 400 days and
 * at most 1,200 points per series, E.28) and names its resolution. Compact
 * graph cards ask for fewer points (`CARD_POINTS`, E.31), so a page of
 * cards stays light; a list's recent graphs come a group of rows at a time
 * (`GRAPHS_PER_REQUEST`, E.52). A card or a row reads its graph only once it
 * comes near the screen (`whenVisible`). Graphs refresh every 60 s, the
 * default poll interval. The lazy reads live here, beside the reads, so a page
 * loads no extra file for them.
 *
 * @example
 * ```ts
 * createQuery(() => interfaceGraphQuery(id, 'traffic', { range: '24h' }));
 * ```
 *
 * @packageDocumentation
 */
import { api, unwrap } from '#lib/api/client.ts';
import type { GraphKind, SourceChoice } from '#lib/api/types.ts';
import type { rangeParams } from '#lib/state/range.ts';
import { keepSame } from './keep.ts';
import { REFRESH } from './policy.ts';

/** Points per series on a compact graph card (UI-016, Appendix E.31). */
export const CARD_POINTS = 120;
/** Points per series on a full graph (the API's cap, E.19). */
export const FULL_POINTS = 1200;
/** Interfaces in one request for several graphs: the API's bound (DASH-001, Appendix E.52). */
export const GRAPHS_PER_REQUEST = 12;

/** Range, source, point cap, and position of a graph request. */
export type GraphParams = ReturnType<typeof rangeParams> & {
	source?: SourceChoice;
	max_points?: number;
	collector?: string | null;
};

/** How near the screen a card or a row starts to read its graph (Appendix E.52). */
export const NEAR = '200px';

/**
 * Call a function once an element comes near the screen, for a lazy graph (UI-016, DASH-001).
 *
 * It stops watching after the first time.
 *
 * @param element - The card or the row.
 * @param then - Called once, the first time.
 * @returns A function that stops watching, for `onMount`'s clean-up.
 */
export function whenVisible(element: Element, then: () => void): () => void {
	const watch = new IntersectionObserver(
		(entries) => {
			if (!entries.some((e) => e.isIntersecting)) return;
			watch.disconnect();
			then();
		},
		{ rootMargin: NEAR }
	);
	watch.observe(element);
	return () => watch.disconnect();
}

/** A list row's compact recent graph: the last 24 h, as a card's (DASH-001, Appendix E.52). */
export const RECENT: GraphParams = { range: '24h', max_points: CARD_POINTS };
/** The header of the column that holds it. */
export const RECENT_LABEL = 'Last 24 h';

/**
 * Fetch one interface graph of a kind.
 *
 * @param id - Interface UUID.
 * @param kind - `traffic`, `packets`, `errors`, or `utilization`.
 * @param query - Graph parameters.
 * @returns The graph answer.
 */
function fetchGraph(id: string, kind: GraphKind, query: GraphParams) {
	const params = { path: { interface_uuid: id }, query };
	switch (kind) {
		case 'traffic':
			return unwrap(api.GET('/api/v1/interfaces/{interface_uuid}/history/traffic', { params }));
		case 'packets':
			return unwrap(api.GET('/api/v1/interfaces/{interface_uuid}/history/packets', { params }));
		case 'errors':
			return unwrap(api.GET('/api/v1/interfaces/{interface_uuid}/history/errors', { params }));
		default:
			return unwrap(api.GET('/api/v1/interfaces/{interface_uuid}/history/utilization', { params }));
	}
}

/**
 * An interface graph (UI-002, 12.6).
 *
 * @param id - Interface UUID.
 * @param kind - The graph kind.
 * @param query - Graph parameters.
 * @param enabled - False until the graph is needed (lazy cards, UI-016).
 * @returns Query options.
 */
export function interfaceGraphQuery(
	id: string,
	kind: GraphKind,
	query: GraphParams,
	enabled = true
) {
	const queryKey = ['graph', id, kind, query] as const;
	return {
		queryKey,
		queryFn: () => fetchGraph(id, kind, query),
		refetchInterval: REFRESH.graph,
		placeholderData: keepSame(queryKey, 3),
		enabled
	};
}

/**
 * The traffic graphs of up to `GRAPHS_PER_REQUEST` interfaces in one request (DASH-001, E.52).
 *
 * @param ids - Interface UUIDs; the answer keeps their order and names those that do not exist.
 * @param query - Graph parameters of every graph.
 * @param enabled - False until one of the rows is on screen.
 * @returns Query options.
 */
export function trafficGraphsQuery(ids: readonly string[], query: GraphParams, enabled: boolean) {
	return {
		queryKey: ['graphs', 'traffic', ids, query] as const,
		queryFn: () =>
			unwrap(
				api.GET('/api/v1/interfaces/history/traffic', {
					params: { query: { ...query, interface: [...ids] } }
				})
			),
		refetchInterval: REFRESH.graph,
		enabled
	};
}

/**
 * An interface's admin and oper state timeline (12.5).
 *
 * @param id - Interface UUID.
 * @param query - Graph parameters (the API keeps the last 7 days of the range).
 * @returns Query options.
 */
export function timelineQuery(id: string, query: GraphParams) {
	const queryKey = ['timeline', id, query] as const;
	return {
		queryKey,
		queryFn: () =>
			unwrap(
				api.GET('/api/v1/interfaces/{interface_uuid}/history/status', {
					params: { path: { interface_uuid: id }, query }
				})
			),
		refetchInterval: REFRESH.graph,
		placeholderData: keepSame(queryKey, 2)
	};
}

/**
 * A device's latency, loss, jitter, and smoke, one set per position (12.6, ICMP-009, MPOS-008).
 *
 * @param id - Device UUID.
 * @param query - Graph parameters.
 * @returns Query options.
 */
export function reachabilityQuery(id: string, query: GraphParams) {
	const queryKey = ['reachability', id, query] as const;
	return {
		queryKey,
		queryFn: () =>
			unwrap(
				api.GET('/api/v1/devices/{device_uuid}/history/reachability', {
					params: { path: { device_uuid: id }, query }
				})
			),
		refetchInterval: REFRESH.graph,
		placeholderData: keepSame(queryKey, 2)
	};
}
