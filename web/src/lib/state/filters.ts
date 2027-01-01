/**
 * List filters kept in the page URL, so a filtered view can be bookmarked and shared
 * (12.3 "saved URL query state", UI-009).
 *
 * `readDeviceFilters` and `readInterfaceFilters` accept only values the API
 * accepts (known buckets, sorts, and admin states; UUID-shaped catalog
 * filters; page sizes within E.19) and drop anything else, so a hand-edited
 * URL cannot produce a 422 loop. `ignoredParams` names what a page
 * does not use, so the page can say so. `toQuery` writes back only what differs
 * from the defaults.
 *
 * @example
 * ```ts
 * readDeviceFilters(new URLSearchParams('bucket=attention&sort=name')).sort; // 'name'
 * ```
 *
 * @packageDocumentation
 */
import type { InterfaceSort, LinkWord } from '#lib/api/types.ts';
import { TIER_VALUES } from '#lib/format/tiers.ts';
import type { DeviceQuery, InterfaceQuery } from '#lib/query/reads.ts';

/** The read side of URL parameters (SvelteKit's `page.url.searchParams` is read-only). */
export type Params = Pick<URLSearchParams, 'get' | 'getAll'>;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const PAGE_SIZES = [25, 50, 100, 250, 500] as const;
export const DEFAULT_PAGE = 100;
/** A longer search or carrier is cut to what the API takes. */
const MAX_TEXT = 256;
const BUCKETS = ['attention', 'active', 'offline'] as const;
const DEVICE_SORTS = ['status', 'name', 'site', 'age'] as const;
/** The states of a port, as the API words them (E.56). */
export const LINK_WORDS = [
	'Up',
	'Down',
	'Admin down',
	'Unknown'
] as const satisfies readonly LinkWord[];
const INTERFACE_SORTS = [
	'priority',
	'attention',
	'attention_utilization',
	'name',
	'traffic',
	'traffic_in',
	'traffic_out',
	'utilization',
	'utilization_in',
	'utilization_out'
] as const satisfies readonly InterfaceSort[];
/** Every device state, mildest first; `ping` polls ICMP alone (E.44). */
export const ADMIN_STATES = ['enabled', 'maintenance', 'ping', 'disabled', 'retired'] as const;
/** The word a person reads for each state; a URL keeps the stored value (E.44 #9). */
export const ADMIN_STATE_LABELS: Record<(typeof ADMIN_STATES)[number], string> = {
	enabled: 'Active',
	maintenance: 'Maintenance',
	ping: 'Ping',
	disabled: 'Disabled',
	retired: 'Retired'
};
/** The order of the WAN page and its kiosk display: down first, then the fullest (E.59 #8). */
export const WAN_SORT = 'attention_utilization' satisfies InterfaceSort;
const LIFECYCLES = ['active', 'inactive', 'stale', 'retired'] as const;
const FRESHNESS = ['fresh', 'stale', 'never'] as const;
/** The states of a device as the overview counts them, with their words (E.62 #7). */
export const DEVICE_STATES = [
	['down', 'Down'],
	['degraded', 'Degraded'],
	['unknown', 'Unknown'],
	['maintenance', 'Maintenance'],
	['ok', 'OK'],
	['not_polled', 'Not polled']
] as const;
const STATE_VALUES = DEVICE_STATES.map(([value]) => value);

/**
 * Return a value if it is one of the allowed ones.
 *
 * @param value - The raw parameter.
 * @param allowed - Accepted values.
 * @returns The value, or `null`.
 */
function oneOf<T extends string>(value: string | null, allowed: readonly T[]): T | null {
	return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : null;
}

/**
 * Read a UUID filter.
 *
 * @param params - The query string.
 * @param name - Parameter name.
 * @returns The UUID in small letters, as the choices have it, or `null`.
 */
function uuid(params: Params, name: string): string | null {
	const value = params.get(name);
	return value && UUID.test(value) ? value.toLowerCase() : null;
}

/**
 * Read the page size.
 *
 * @param params - The query string.
 * @returns One of `PAGE_SIZES`, else the default.
 */
export function pageSize(params: Params): number {
	const n = Number(params.get('limit'));
	return (PAGE_SIZES as readonly number[]).includes(n) ? n : DEFAULT_PAGE;
}

/**
 * Read the device list filters (12.3, UI-005, UI-009).
 *
 * @param params - The page's query string.
 * @returns API query parameters (without the cursor).
 */
export function readDeviceFilters(params: Params): DeviceQuery {
	const buckets = params.getAll('bucket').filter((b) => oneOf(b, BUCKETS) !== null);
	const freshness = params.getAll('freshness').filter((f) => oneOf(f, FRESHNESS) !== null);
	const states = params.getAll('state').filter((s) => oneOf(s, STATE_VALUES) !== null);
	return {
		search: (params.get('search') ?? '').slice(0, MAX_TEXT),
		bucket: buckets as DeviceQuery['bucket'],
		state: states as DeviceQuery['state'],
		freshness: freshness as DeviceQuery['freshness'],
		collector: uuid(params, 'collector'),
		reached_by_one: params.get('reached_by_one') === 'true' ? true : undefined,
		not_on_everywhere: params.get('not_on_everywhere') === 'true' ? true : undefined,
		sort: oneOf(params.get('sort'), DEVICE_SORTS) ?? 'status',
		include_retired: params.get('include_retired') === 'true',
		region: uuid(params, 'region'),
		site: uuid(params, 'site'),
		tag: uuid(params, 'tag'),
		group: uuid(params, 'group'),
		carrier: params.get('carrier')?.slice(0, MAX_TEXT) || null,
		operator: params.get('operator')?.slice(0, MAX_TEXT) || null,
		hid: uuid(params, 'hid'),
		model: uuid(params, 'model'),
		admin_state: oneOf(params.get('admin_state'), ADMIN_STATES),
		limit: pageSize(params)
	};
}

/**
 * Read the global interface list filters (12.5).
 *
 * @param params - The page's query string.
 * @param sort - The page's own order, when the address names none.
 * @returns API query parameters (without the cursor).
 */
export function readInterfaceFilters(
	params: Params,
	sort: InterfaceSort = 'priority'
): InterfaceQuery {
	const wan = params.get('wan');
	return {
		search: (params.get('search') ?? '').slice(0, MAX_TEXT),
		sort: oneOf(params.get('sort'), INTERFACE_SORTS) ?? sort,
		state: oneOf(params.get('state'), LINK_WORDS),
		region: uuid(params, 'region'),
		site: uuid(params, 'site'),
		tag: uuid(params, 'tag'),
		group: uuid(params, 'group'),
		carrier: params.get('carrier')?.slice(0, MAX_TEXT) || null,
		wan: wan === 'true' ? true : wan === 'false' ? false : undefined,
		interest: oneOf(params.get('interest'), TIER_VALUES),
		lifecycle: oneOf(params.get('lifecycle'), LIFECYCLES),
		include_retired: params.get('include_retired') === 'true',
		unclassified: params.get('unclassified') === 'true' ? true : undefined,
		collector: uuid(params, 'collector'),
		limit: pageSize(params)
	};
}

/** At most this many ignored parameters are named, each cut to this length (E.31). */
const MAX_NAMED = 5;
const MAX_NAME_SHOWN = 64;

/**
 * Find the address parameters that a page does not use: unknown ones, and known ones whose
 * value it cannot read.
 *
 * @param params - The page's query string: anyone's text.
 * @param read - What the page read from it, by parameter.
 * @returns Their names, bounded, with `?` for what does not print, and how many more there are.
 */
export function ignoredParams(
	params: Pick<URLSearchParams, 'entries'>,
	read: object
): { names: string[]; more: number } {
	const values = new Map<string, unknown>(Object.entries(read));
	const used = (name: string, value: string): boolean =>
		values.has(name) &&
		(value === '' ||
			[values.get(name)]
				.flat()
				.some((v) => String(v).toLowerCase() === value.slice(0, MAX_TEXT).toLowerCase()));
	const ignored = [...params.entries()].filter(([name, value]) => name && !used(name, value));
	const found = [...new Set(ignored.map(([name]) => name))];
	const names = found
		.slice(0, MAX_NAMED)
		.map((name) => [...name].slice(0, MAX_NAME_SHOWN).join(''))
		.map((name) => name.replace(/(?! )[\p{C}\p{Z}]/gu, '?'));
	return { names, more: found.length - names.length };
}

/**
 * Choices for the list filters' select controls, from the catalog. A region's `name` is its
 * path, and a site's has its region's path, so no two read the same. A retired one's ends with
 * "(retired)", and only a choice of a site for a device leaves it out (E.37).
 */
export interface FilterOptions {
	regions: { id: string; name: string }[];
	sites: { id: string; name: string; retired: boolean }[];
	tags: { id: string; name: string }[];
	groups: { id: string; name: string }[];
	collectors: { id: string; name: string }[];
}

const DEFAULTS: Record<string, unknown> = {
	search: '',
	sort: undefined,
	include_retired: false,
	limit: DEFAULT_PAGE
};

/**
 * Write filters back to a query string, leaving out defaults and empty values.
 *
 * @param filters - Filters as read.
 * @param defaultSort - The list's default sort, left out of the URL.
 * @returns The query string without `?`.
 */
export function toQuery(filters: Record<string, unknown>, defaultSort: string): string {
	const search = new URLSearchParams();
	for (const [name, value] of Object.entries(filters)) {
		if (value === null || value === undefined || value === DEFAULTS[name]) continue;
		if (name === 'sort' && value === defaultSort) continue;
		if (Array.isArray(value)) value.forEach((v) => search.append(name, String(v)));
		else search.set(name, String(value));
	}
	return search.toString();
}
