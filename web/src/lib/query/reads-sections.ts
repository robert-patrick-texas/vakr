/**
 * Query options for the graphs of a custom page: pings, traffic, packets, errors, states and volumes
 * (Appendix E.60, E.61, E.63).
 *
 * Every read of a graph or a plot goes through `graphGate`, so at most four run at one time. The
 * window of a page is closed: what was read of it never changes, so nothing is read twice. A new
 * window, or a new answer of the page (`moment`), is a new read, and the drawing keeps the old one of the
 * same subject until it is there (`keep.ts`). An answer that no graph shows any more leaves the memory
 * after a minute.
 *
 * @example
 * ```ts
 * createQuery(() => pingsQuery(['0190…'], window, 150));
 * ```
 *
 * @packageDocumentation
 */
import { api, unwrap } from '#lib/api/client.ts';
import type { GraphView, LatencyView, TimelineView, VolumeBatchView } from '#lib/api/types.ts';
import { isLong, rangeName, type GraphWindow, type PageTime } from '#lib/dashboards/window.ts';
import { graphGate } from './gate.ts';
import { keepAmong, keepSame } from './keep.ts';
import { reachabilityQuery } from './reads-history.ts';

/** Sites, or interfaces, whose graphs one request reads (E.63 #3). */
export const SUBJECTS_PER_REQUEST = 6;

/** A closed window is read once, and dropped soon after nothing shows it (E.63 #2). */
export const CLOSED = {
	staleTime: Infinity,
	gcTime: 60_000,
	refetchInterval: false,
	refetchOnWindowFocus: false
} as const;

type Asked = { signal: AbortSignal };

/**
 * How many subjects one request of a window names.
 *
 * @param window - The window.
 * @returns 1 for more than 7 days, where the routes for several end.
 */
export function perRequest(window: GraphWindow): number {
	return isLong(window) ? 1 : SUBJECTS_PER_REQUEST;
}

/**
 * The pings of some devices over a window, each collector apart.
 *
 * @param ids - Device UUIDs: at most `perRequest(window)`.
 * @param window - The window.
 * @param points - Points of each series.
 * @param shown - The device of the answer that is drawn: its old pings stay until the new ones come.
 * @returns Query options; the data is one answer for each device that exists.
 */
export function pingsQuery(
	ids: readonly string[],
	window: GraphWindow,
	points: number,
	shown: string | null = null
) {
	const query = { ...window, max_points: points };
	const read = async (signal: AbortSignal): Promise<LatencyView[]> => {
		const [first = ''] = ids;
		if (!isLong(window)) {
			const params = { query: { ...query, device: [...ids] } };
			const many = api.GET('/api/v1/devices/history/reachability', { params, signal });
			return (await unwrap(many)).devices;
		}
		const params = { path: { device_uuid: first }, query };
		const one = api.GET('/api/v1/devices/{device_uuid}/history/reachability', { params, signal });
		return [await unwrap(one)];
	};
	const queryKey = ['pings', ids, query] as const;
	return {
		queryKey,
		queryFn: ({ signal }: Asked) => graphGate.run(() => read(signal), signal),
		...CLOSED,
		placeholderData: keepAmong(queryKey, 0, shown)
	};
}

/**
 * The pings of one device over a window as its own page reads them: with every single probe while
 * the window is short (12.6, E.28).
 *
 * @param id - Device UUID.
 * @param window - The window.
 * @param points - Points of each series.
 * @returns Query options, under the same key as `reachabilityQuery`.
 */
export function pingsOfDevice(id: string, window: GraphWindow, points: number) {
	const { queryKey, queryFn } = reachabilityQuery(id, { ...window, max_points: points });
	return {
		queryKey,
		queryFn: ({ signal }: Asked) => graphGate.run(queryFn, signal),
		...CLOSED,
		placeholderData: keepSame(queryKey, 2)
	};
}

/** The graphs that the routes for several interfaces have. */
type GraphOf = 'traffic' | 'packets' | 'errors';

/**
 * The graphs of some interfaces over a window: one request for all of them, on one time grid.
 *
 * @param kind - Which graph.
 * @param ids - Interface UUIDs: at most `perRequest(window)`.
 * @param window - The window.
 * @param points - Points of each series.
 * @param collector - The one collector to read; null for every one.
 * @param shown - The interface of the answer that is drawn: its old graph stays until the new one comes.
 * @returns Query options; the data is one graph for each interface that exists.
 */
function graphsQuery(
	kind: GraphOf,
	ids: readonly string[],
	window: GraphWindow,
	points: number,
	collector: string | null,
	shown: string | null
) {
	const query = { ...window, max_points: points, collector };
	const read = async (signal: AbortSignal): Promise<GraphView[]> => {
		const [first = ''] = ids;
		if (isLong(window)) return [await readOne(kind, first, query, signal)];
		const params = { query: { ...query, interface: [...ids], grid: true } };
		const many = api.GET(`/api/v1/interfaces/history/${kind}`, { params, signal });
		return (await unwrap(many)).graphs;
	};
	const queryKey = [`${kind} of several`, ids, collector, query] as const;
	return {
		queryKey,
		queryFn: ({ signal }: Asked) => graphGate.run(() => read(signal), signal),
		...CLOSED,
		placeholderData: keepAmong(queryKey, 1, shown)
	};
}

/**
 * Read one graph of one interface.
 *
 * @param kind - Which graph.
 * @param id - Interface UUID.
 * @param query - The window, the points and the collector.
 * @param signal - Ends the request.
 * @returns The graph.
 */
function readOne(
	kind: GraphOf,
	id: string,
	query: GraphWindow & { max_points: number; collector: string | null },
	signal: AbortSignal
): Promise<GraphView> {
	const params = { path: { interface_uuid: id }, query };
	return unwrap(api.GET(`/api/v1/interfaces/{interface_uuid}/history/${kind}`, { params, signal }));
}

/**
 * The traffic of some interfaces over a window.
 *
 * @param ids - Interface UUIDs: at most `perRequest(window)`.
 * @param window - The window.
 * @param points - Points of each series.
 * @param collector - The one collector to read; null for every one.
 * @param shown - The interface of the answer that is drawn: its old graph stays until the new one comes.
 * @returns Query options; the data is one graph for each interface that exists.
 */
export function trafficsQuery(
	ids: readonly string[],
	window: GraphWindow,
	points: number,
	collector: string | null,
	shown: string | null = null
) {
	return graphsQuery('traffic', ids, window, points, collector, shown);
}

/**
 * The packets of some interfaces over a window, or their errors with the dropped packets.
 *
 * @param kind - Which graph.
 * @param ids - Interface UUIDs: at most `perRequest(window)`.
 * @param window - The window.
 * @param points - Points of each series.
 * @param collector - The one collector to read; null for every one.
 * @returns Query options; the data is one graph for each interface that exists.
 */
export function portsQuery(
	kind: 'packets' | 'errors',
	ids: readonly string[],
	window: GraphWindow,
	points: number,
	collector: string | null
) {
	return graphsQuery(kind, ids, window, points, collector, null);
}

/**
 * The packets of one interface over a window, or its errors with the dropped packets.
 *
 * @param kind - Which graph.
 * @param id - Interface UUID.
 * @param window - The window.
 * @param points - Points of each series.
 * @param collector - The one collector to read; null for every one.
 * @returns Query options.
 */
export function portQuery(
	kind: 'packets' | 'errors',
	id: string,
	window: GraphWindow,
	points: number,
	collector: string | null
) {
	const query = { ...window, max_points: points, collector };
	const queryKey = [kind, id, collector, query] as const;
	return {
		queryKey,
		queryFn: ({ signal }: Asked): Promise<GraphView> =>
			graphGate.run(() => readOne(kind, id, query, signal), signal),
		...CLOSED,
		placeholderData: keepSame(queryKey, 3)
	};
}

/**
 * The admin and the oper state of one interface over a window; the API keeps the last 7 days of it.
 *
 * @param id - Interface UUID.
 * @param window - The window.
 * @param collector - The one collector to read; null for the API's own choice.
 * @returns Query options.
 */
export function stateQuery(id: string, window: GraphWindow, collector: string | null) {
	const params = { path: { interface_uuid: id }, query: { ...window, collector } };
	const queryKey = ['states', id, collector, window] as const;
	return {
		queryKey,
		queryFn: ({ signal }: Asked): Promise<TimelineView> =>
			graphGate.run(
				() =>
					unwrap(api.GET('/api/v1/interfaces/{interface_uuid}/history/status', { params, signal })),
				signal
			),
		...CLOSED,
		placeholderData: keepSame(queryKey, 3)
	};
}

/**
 * The octets that some interfaces carried in a window, and the time that was not measured.
 *
 * @param ids - Interface UUIDs, at most 12.
 * @param time - The page's window, at most 90 days, and its preset.
 * @param collector - The one collector to read; null for every one.
 * @returns Query options. The last answer stays for a refresh alone: the octets of another range would stand
 * under the name of this one.
 */
export function volumesQuery(ids: readonly string[], time: PageTime, collector: string | null) {
	const { window } = time;
	const params = { query: { ...window, collector, interface: [...ids] } };
	const queryKey = ['volumes', ids, collector, rangeName(time), window] as const;
	return {
		queryKey,
		queryFn: ({ signal }: Asked): Promise<VolumeBatchView> =>
			graphGate.run(
				() => unwrap(api.GET('/api/v1/interfaces/history/volume', { params, signal })),
				signal
			),
		...CLOSED,
		placeholderData: keepSame(queryKey, 4)
	};
}
