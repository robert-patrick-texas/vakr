/**
 * Query options for the sections of a custom page: pings and traffic of several subjects,
 * latency against usual, volumes, and what the editor asks for (Appendix E.60, E.61, E.63).
 *
 * Every read of a graph or a plot goes through `graphGate`, so at most four run at one time. The
 * window of a page is closed: what was read of it never changes, so nothing is read twice. A new
 * window, or a new answer of the page (`moment`), is a new read, and the drawing keeps the old one until
 * it is there. An answer that no graph shows any more leaves the memory after a minute.
 *
 * @example
 * ```ts
 * createQuery(() => pingsQuery(['0190…'], window, 150));
 * ```
 *
 * @packageDocumentation
 */
import { keepPreviousData } from '@tanstack/svelte-query';
import { api, unwrap } from '#lib/api/client.ts';
import type { GraphView, LatencyView, VolumeBatchView } from '#lib/api/types.ts';
import { isLong, type GraphWindow } from '#lib/dashboards/window.ts';
import { graphGate } from './gate.ts';
import { REFRESH } from './policy.ts';
import { reachabilityQuery } from './reads-history.ts';

/** Sites, or interfaces, whose graphs one request reads (E.63 #3). */
export const SUBJECTS_PER_REQUEST = 6;
/** Devices that one latency request names (E.60 #7). */
export const DEVICES_PER_REQUEST = 100;

/** A closed window is read once, and dropped soon after nothing shows it (E.63 #2). */
export const CLOSED = {
	staleTime: Infinity,
	gcTime: 60_000,
	refetchInterval: false,
	refetchOnWindowFocus: false,
	placeholderData: keepPreviousData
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
 * @returns Query options; the data is one answer for each device that exists.
 */
export function pingsQuery(ids: readonly string[], window: GraphWindow, points: number) {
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
	return {
		queryKey: ['pings', ids, query] as const,
		queryFn: ({ signal }: Asked) => graphGate.run(() => read(signal), signal),
		...CLOSED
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
		...CLOSED
	};
}

/**
 * The traffic of some interfaces over a window.
 *
 * @param ids - Interface UUIDs: at most `perRequest(window)`.
 * @param window - The window.
 * @param points - Points of each series.
 * @param collector - The one collector to read; null for every one.
 * @returns Query options; the data is one graph for each interface that exists.
 */
export function trafficsQuery(
	ids: readonly string[],
	window: GraphWindow,
	points: number,
	collector: string | null
) {
	const query = { ...window, max_points: points, collector };
	const read = async (signal: AbortSignal): Promise<GraphView[]> => {
		const [first = ''] = ids;
		if (!isLong(window)) {
			const params = { query: { ...query, interface: [...ids], grid: true } };
			const many = api.GET('/api/v1/interfaces/history/traffic', { params, signal });
			return (await unwrap(many)).graphs;
		}
		const params = { path: { interface_uuid: first }, query };
		const one = api.GET('/api/v1/interfaces/{interface_uuid}/history/traffic', { params, signal });
		return [await unwrap(one)];
	};
	return {
		queryKey: ['traffics', ids, query] as const,
		queryFn: ({ signal }: Asked) => graphGate.run(() => read(signal), signal),
		...CLOSED
	};
}

/**
 * The errors and the dropped packets of one interface over a window.
 *
 * @param id - Interface UUID.
 * @param window - The window.
 * @param points - Points of each series.
 * @param collector - The one collector to read; null for every one.
 * @returns Query options.
 */
export function errorsQuery(
	id: string,
	window: GraphWindow,
	points: number,
	collector: string | null
) {
	const query = { ...window, max_points: points, collector };
	const params = { path: { interface_uuid: id }, query };
	return {
		queryKey: ['errors', id, query] as const,
		queryFn: ({ signal }: Asked) =>
			graphGate.run(
				() =>
					unwrap(api.GET('/api/v1/interfaces/{interface_uuid}/history/errors', { params, signal })),
				signal
			),
		...CLOSED
	};
}

/**
 * The octets that some interfaces carried in a window, and the time that was not measured.
 *
 * @param ids - Interface UUIDs, at most 12.
 * @param window - The window, at most 90 days.
 * @param collector - The one collector to read; null for every one.
 * @returns Query options.
 */
export function volumesQuery(
	ids: readonly string[],
	window: GraphWindow,
	collector: string | null
) {
	const params = { query: { ...window, collector, interface: [...ids] } };
	return {
		queryKey: ['volumes', ids, window, collector] as const,
		queryFn: ({ signal }: Asked): Promise<VolumeBatchView> =>
			graphGate.run(
				() => unwrap(api.GET('/api/v1/interfaces/history/volume', { params, signal })),
				signal
			),
		...CLOSED
	};
}

/**
 * Latency now against usual, for some devices.
 *
 * @param ids - Device UUIDs, at most `DEVICES_PER_REQUEST`.
 * @param moment - When the page's answer was worked out: a new one reads anew.
 * @returns Query options.
 */
export function latencyQuery(ids: readonly string[], moment: string) {
	const params = { query: { device: [...ids], limit: DEVICES_PER_REQUEST } };
	return {
		queryKey: ['latency', ids, moment] as const,
		queryFn: ({ signal }: Asked) =>
			graphGate.run(() => unwrap(api.GET('/api/v1/latency', { params, signal })), signal),
		...CLOSED
	};
}

/**
 * Latency now against usual, for every device of one site.
 *
 * @param site - Site UUID.
 * @param moment - When the page's answer was worked out: a new one reads anew.
 * @returns Query options.
 */
export function siteLatencyQuery(site: string, moment: string) {
	const params = { query: { site, limit: 500 } };
	return {
		queryKey: ['latency', 'site', site, moment] as const,
		queryFn: ({ signal }: Asked) =>
			graphGate.run(() => unwrap(api.GET('/api/v1/latency', { params, signal })), signal),
		...CLOSED
	};
}

/**
 * How many devices of each site need attention, for the names on a map (E.60 #15).
 *
 * @param moment - When the page's answer was worked out: a new one reads anew.
 * @returns Query options; the data is, for each site's ID, those in trouble and all it has.
 */
export function siteTroubleQuery(moment: string) {
	return {
		queryKey: ['site-trouble', moment] as const,
		queryFn: async ({ signal }: Asked): Promise<ReadonlyMap<string, readonly [number, number]>> => {
			const ask = () => unwrap(api.GET('/api/v1/site-summaries', { signal }));
			const { sites } = await graphGate.run(ask, signal);
			return new Map(sites.map((s) => [s.site_id ?? 'none', [s.trouble_total, s.devices]]));
		},
		...CLOSED
	};
}

/** Which part of which section to read. */
export interface SectionPart {
	board: { id: string; version: number };
	/** Its place on the page, from 0. */
	number: number;
	/** Rows, graphs, sites or devices to pass over. */
	offset: number;
	device: string | null;
	/** When the page's answer was worked out: a new one reads anew. */
	moment: string;
}

/**
 * The next page of one section (E.61 #13).
 *
 * @param part - Which part of which section.
 * @returns Query options.
 */
export function sectionQuery(part: SectionPart) {
	const { board, number, offset, device } = part;
	const params = {
		path: { dashboard_uuid: board.id, number },
		query: { version: board.version, offset, device }
	};
	return {
		queryKey: ['dashboard-section', part] as const,
		queryFn: ({ signal }: Asked) =>
			unwrap(api.GET('/api/v1/dashboards/{dashboard_uuid}/sections/{number}', { params, signal })),
		...CLOSED
	};
}

/**
 * The admin's settings for moves and shadows (E.60 #19).
 *
 * @returns Query options.
 */
export function displayQuery() {
	return {
		queryKey: ['display'] as const,
		queryFn: () => unwrap(api.GET('/api/v1/settings/display')),
		staleTime: REFRESH.graph
	};
}

/**
 * The devices, and the groups of them, that fit a text (E.61 #20).
 *
 * @param q - What a person typed; empty for the first groups.
 * @returns Query options.
 */
export function choicesQuery(q: string) {
	return {
		queryKey: ['dashboard-choices', q] as const,
		queryFn: ({ signal }: Asked) =>
			unwrap(api.GET('/api/v1/dashboards/choices', { params: { query: { q } }, signal })),
		placeholderData: keepPreviousData
	};
}
