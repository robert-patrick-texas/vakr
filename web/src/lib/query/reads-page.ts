/**
 * Query options for what a custom page reads beside its graphs: latency against usual, the next part of a
 * section, the admin's settings, and what the editor offers (Appendix E.60, E.61, E.63).
 *
 * What a plot reads goes through `graphGate`, as the graphs do. The answer about one site stays on the
 * screen for that site only (`keep.ts`).
 *
 * @example
 * ```ts
 * createQuery(() => siteLatencyQuery('0190…', moment));
 * ```
 *
 * @packageDocumentation
 */
import { keepPreviousData } from '@tanstack/svelte-query';
import { api, unwrap } from '#lib/api/client.ts';
import { graphGate } from './gate.ts';
import { keepSame } from './keep.ts';
import { REFRESH } from './policy.ts';
import { CLOSED } from './reads-sections.ts';

/** Devices that one latency request names (E.60 #7). */
export const DEVICES_PER_REQUEST = 100;

type Asked = { signal: AbortSignal };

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
	const queryKey = ['latency', 'site', site, moment] as const;
	return {
		queryKey,
		queryFn: ({ signal }: Asked) =>
			graphGate.run(() => unwrap(api.GET('/api/v1/latency', { params, signal })), signal),
		...CLOSED,
		placeholderData: keepSame(queryKey, 3)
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
		...CLOSED,
		// The one subject is the network.
		placeholderData: keepPreviousData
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
	const subject = [board.id, number, device];
	const queryKey = ['dashboard-section', subject, part] as const;
	return {
		queryKey,
		queryFn: ({ signal }: Asked) =>
			unwrap(api.GET('/api/v1/dashboards/{dashboard_uuid}/sections/{number}', { params, signal })),
		...CLOSED,
		placeholderData: keepSame(queryKey, 2)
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
 * The devices, and the groups of them, that fit a text (E.61 #20). The answer to another text is never
 * offered (E.63 #9).
 *
 * @param q - What a person typed; empty for the first groups.
 * @returns Query options.
 */
export function choicesQuery(q: string) {
	return {
		queryKey: ['dashboard-choices', q] as const,
		queryFn: ({ signal }: Asked) =>
			unwrap(api.GET('/api/v1/dashboards/choices', { params: { query: { q } }, signal }))
	};
}
