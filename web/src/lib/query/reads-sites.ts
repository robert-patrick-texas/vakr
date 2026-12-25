/**
 * Query options for the sites at a glance, the devices of one site, and what the lists of devices
 * show beside them: the delay now and the last 24 hours (UI-008, UI-009; Appendix E.60, E.62).
 *
 * @example
 * ```ts
 * createQuery(() => siteSummariesQuery());
 * ```
 *
 * @packageDocumentation
 */
import { keepPreviousData } from '@tanstack/svelte-query';
import { api, unwrap } from '#lib/api/client.ts';
import type { DeviceListPage } from '#lib/api/types.ts';
import { DRAWN_ONE_BY_ONE } from '#lib/sites/board.ts';
import { REFRESH } from './policy.ts';

/** Rows of one page of the device list: the API's cap (E.19). */
const PAGE = 500;
/** Pages that the page of a site reads: 2,000 devices (E.62 #9). */
const PAGES = 4;
/** Devices in one request for history (E.60 #10); so many lines a list shows at a time (E.62 #3). */
export const STRIPS_PER_REQUEST = 24;
/** Points to ask for, so that a day has its 96 steps of 15 minutes: the API keeps two spare (E.62 #3). */
export const STRIP_POINTS = 98;
/** The last 24 hours in steps of 15 minutes (E.62 #3). */
const DAY = { range: '24h', max_points: STRIP_POINTS } as const;

/**
 * Every site in use with its devices by state and by kind, and those in trouble (E.60 #15).
 *
 * @returns Query options.
 */
export function siteSummariesQuery() {
	return {
		queryKey: ['site-summaries'] as const,
		queryFn: () => unwrap(api.GET('/api/v1/site-summaries')),
		refetchInterval: REFRESH.list,
		placeholderData: keepPreviousData
	};
}

/**
 * The devices of a site by name, for the squares of its tile (E.62 #5).
 *
 * @param site - Site UUID.
 * @param trouble - Changes when the trouble at the site does: only then are the names read again.
 * @returns Query options.
 */
export function siteNamesQuery(site: string, trouble: string) {
	const query = { site, limit: DRAWN_ONE_BY_ONE };
	return {
		queryKey: ['devices', 'names', site, trouble] as const,
		queryFn: () => unwrap(api.GET('/api/v1/devices', { params: { query } })),
		staleTime: Infinity,
		placeholderData: keepPreviousData
	};
}

/** The devices of one site, from as many pages as they take. */
export interface SiteDevices extends DeviceListPage {
	/** More devices than the page reads. */
	cut: boolean;
}

/**
 * Every device of a site, the worst first, then our order (E.60 #23, E.62 #9).
 *
 * @param site - Site UUID.
 * @returns Query options.
 */
export function siteDevicesQuery(site: string) {
	return {
		queryKey: ['devices', 'site', site] as const,
		queryFn: async (): Promise<SiteDevices> => {
			const rows = new Map<string, DeviceListPage['rows'][number]>();
			let cursor: string | null = null;
			let last: DeviceListPage | null = null;
			for (let n = 0; n < PAGES && (last === null || cursor !== null); n++) {
				const query: { site: string; limit: number; cursor: string | null } = {
					site,
					limit: PAGE,
					cursor
				};
				last = await unwrap(api.GET('/api/v1/devices', { params: { query } }));
				// A device that changes its place between two reads can come twice.
				for (const row of last.rows) if (!rows.has(row.device_id)) rows.set(row.device_id, row);
				cursor = last.page.next_cursor ?? null;
			}
			return { ...(last as DeviceListPage), rows: [...rows.values()], cut: cursor !== null };
		},
		refetchInterval: REFRESH.list
	};
}

/**
 * Every interface of a device in the order of its page, for arranging them: up to 1,000, and then the
 * Ignored ones (E.42 #4, E.49 #12, E.62 #15).
 *
 * @param id - Device UUID.
 * @returns Query options; `cut` says that the device has more.
 */
export function orderedInterfacesQuery(id: string) {
	const path = { device_uuid: id };
	const read = (query: { limit: number; cursor?: string | null; interest?: 'ignored' }) =>
		unwrap(api.GET('/api/v1/devices/{device_uuid}/interfaces', { params: { path, query } }));
	return {
		queryKey: ['device-interfaces', id, 'ordered'] as const,
		queryFn: async () => {
			const first = await read({ limit: PAGE });
			const cursor = first.page.next_cursor ?? null;
			const second = cursor === null ? null : await read({ limit: PAGE, cursor });
			const ignored = await read({ limit: PAGE, interest: 'ignored' });
			return {
				rows: [...first.rows, ...(second?.rows ?? []), ...ignored.rows],
				cut: Boolean(second?.page.next_cursor ?? ignored.page.next_cursor)
			};
		}
	};
}

/**
 * The delay, the loss and the jitter of some devices now, each collector apart (E.60 #7).
 *
 * @param device - Device UUIDs, 1 to 100.
 * @returns Query options; no request without a device.
 */
export function delaysQuery(device: readonly string[]) {
	const query = { device: [...device], limit: 100 };
	return {
		queryKey: ['latency', 'devices', device] as const,
		queryFn: () => unwrap(api.GET('/api/v1/latency', { params: { query } })),
		enabled: device.length > 0,
		refetchInterval: REFRESH.list,
		placeholderData: keepPreviousData
	};
}

/**
 * The pings of the last 24 hours of some devices, for the strips of a list (E.60 #10).
 *
 * @param device - Device UUIDs, 1 to 24.
 * @returns Query options; no request without a device.
 */
export function dayPingsQuery(device: readonly string[]) {
	const query = { device: [...device], ...DAY };
	return {
		queryKey: ['reachability', 'day', device] as const,
		queryFn: () => unwrap(api.GET('/api/v1/devices/history/reachability', { params: { query } })),
		enabled: device.length > 0,
		refetchInterval: REFRESH.graph,
		placeholderData: keepPreviousData
	};
}
