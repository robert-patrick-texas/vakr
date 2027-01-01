/**
 * Query options for the catalog, collectors, identity reviews, search, and health
 * (12.1, 12.3, UI-001, UI-009, IFID-007).
 *
 * Regions, sites, tags, and groups change rarely, so they are cached for 5 minutes
 * without polling; collector health and reviews refresh on the E.31
 * intervals; search runs only when asked.
 *
 * @example
 * ```ts
 * createQuery(() => searchQuery('core'));
 * ```
 *
 * @packageDocumentation
 */
import { keepPreviousData } from '@tanstack/svelte-query';
import { api, unwrap } from '#lib/api/client.ts';
import { keepSame } from './keep.ts';
import { everyPage } from './pages.ts';
import { REFRESH } from './policy.ts';

const CATALOG_TTL = 5 * 60 * 1000;
/** Rows per catalog page; the API allows up to 500 (E.19). */
export const CATALOG_PAGE = 500;

/**
 * The SNMP credentials a device may name, without secrets (admin; E.51).
 *
 * @returns Query options; a caller who is not an admin gets an error and no list.
 */
export function credentialsQuery() {
	return {
		queryKey: ['catalog', 'credentials'] as const,
		queryFn: () => unwrap(api.GET('/api/v1/credentials')),
		staleTime: CATALOG_TTL,
		retry: false
	};
}

/**
 * Every site, retired ones included, with code, region, and time zone.
 *
 * @returns Query options.
 */
export function sitesQuery() {
	return {
		queryKey: ['catalog', 'sites'] as const,
		queryFn: () =>
			everyPage((cursor) =>
				unwrap(api.GET('/api/v1/sites', { params: { query: { limit: CATALOG_PAGE, cursor } } }))
			),
		staleTime: CATALOG_TTL,
		placeholderData: keepPreviousData
	};
}

/**
 * Every region, retired ones included, with its path, parent, and owner (META-014).
 *
 * @returns Query options.
 */
export function regionsQuery() {
	return {
		queryKey: ['catalog', 'regions'] as const,
		queryFn: () =>
			everyPage((cursor) =>
				unwrap(api.GET('/api/v1/regions', { params: { query: { limit: CATALOG_PAGE, cursor } } }))
			),
		staleTime: CATALOG_TTL,
		placeholderData: keepPreviousData
	};
}

/**
 * One page of tags or groups.
 *
 * @param kind - Which catalog.
 * @param cursor - Page cursor.
 * @returns Query options.
 */
export function labelsQuery(kind: 'tags' | 'groups', cursor: string | null = null) {
	const query = { params: { query: { limit: CATALOG_PAGE, cursor } } };
	return {
		queryKey: ['catalog', kind, cursor] as const,
		queryFn: () =>
			kind === 'tags'
				? unwrap(api.GET('/api/v1/tags', query))
				: unwrap(api.GET('/api/v1/groups', query)),
		staleTime: CATALOG_TTL,
		placeholderData: keepPreviousData
	};
}

/**
 * Every polling position with its latest health report (UI-001 collector health).
 *
 * @returns Query options.
 */
export function collectorsQuery() {
	return {
		queryKey: ['collectors'] as const,
		queryFn: () => unwrap(api.GET('/api/v1/collectors', { params: { query: { limit: 500 } } })),
		refetchInterval: REFRESH.health
	};
}

/**
 * Every collector, the retired ones too, for admins (MPOS-012).
 *
 * @returns Query options.
 */
export function collectorRecordsQuery() {
	return {
		queryKey: ['collector-records'] as const,
		queryFn: () => unwrap(api.GET('/api/v1/collectors/records')),
		refetchInterval: REFRESH.health
	};
}

/**
 * The API's own health: components with reasons, the release, the start time.
 *
 * @returns Query options.
 */
export function healthQuery() {
	return {
		queryKey: ['health-detail'] as const,
		queryFn: () => unwrap(api.GET('/api/v1/health/detail')),
		refetchInterval: REFRESH.health
	};
}

/**
 * The Health page's graphs over a range, the slowest devices, and the slowest requests (E.45).
 *
 * @param range - `1h`, `24h`, or `7d`.
 * @returns Query options.
 */
export function perfQuery(range: '1h' | '24h' | '7d') {
	return {
		queryKey: ['health-performance', range] as const,
		queryFn: () => unwrap(api.GET('/api/v1/health/performance', { params: { query: { range } } })),
		refetchInterval: REFRESH.graph
	};
}

/**
 * Each local collector's state with its reasons, and the recent problems (E.44).
 *
 * @returns Query options.
 */
export function troubleQuery() {
	return {
		queryKey: ['trouble'] as const,
		queryFn: () => unwrap(api.GET('/api/v1/trouble')),
		refetchInterval: REFRESH.health
	};
}

/**
 * Every check of `vakr check health` but `api`, with status and sentence (admin, E.44).
 *
 * @returns Query options.
 */
export function checksQuery() {
	return {
		queryKey: ['health-checks'] as const,
		queryFn: () => unwrap(api.GET('/api/v1/health/checks')),
		refetchInterval: REFRESH.health
	};
}

/**
 * One page of open identity reviews, oldest first (IFID-007).
 *
 * @param device - Only this device's reviews, if set.
 * @param cursor - Page cursor.
 * @returns Query options.
 */
export function reviewsQuery(device: string | null, cursor: string | null) {
	const queryKey = ['reviews', device, cursor] as const;
	return {
		queryKey,
		queryFn: () =>
			unwrap(
				api.GET('/api/v1/identity-reviews', { params: { query: { device, cursor, limit: 50 } } })
			),
		refetchInterval: REFRESH.reviews,
		placeholderData: keepSame(queryKey, 2)
	};
}

/**
 * Global search (12.1, UI-017).
 *
 * @param q - Plain text, at most 256 characters.
 * @returns Query options; disabled for empty text.
 */
export function searchQuery(q: string) {
	return {
		queryKey: ['search', q] as const,
		queryFn: () => unwrap(api.GET('/api/v1/search', { params: { query: { q, per_kind: 50 } } })),
		enabled: q.trim().length > 0,
		placeholderData: keepPreviousData
	};
}
