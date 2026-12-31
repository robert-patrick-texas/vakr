/**
 * Query options for custom dashboards: the list, a definition, and a resolved view (UI-004).
 *
 * The view is one bounded request per refresh (DASH-T06): the API resolves
 * every widget server-side. It refreshes at the dashboard's own
 * `refresh_s` once the first answer says what that is, unless a kiosk
 * display overrides it; the list and definitions do not poll.
 *
 * @example
 * ```ts
 * createQuery(() => dashboardViewQuery(id));
 * ```
 *
 * @packageDocumentation
 */
import { api, unwrap } from '#lib/api/client.ts';
import type { DashboardView } from '#lib/api/types.ts';
import { LIMITS, draftWith, fromDefinition, newDraft, type Draft } from '#lib/dashboards/editor.ts';
import type { Together } from '#lib/dashboards/together.ts';
import { FORM_RECORD, REFRESH } from './policy.ts';

/** Dashboards the list reads at once: the API keeps at most 200 (E.31). */
export const DASHBOARD_LIST_LIMIT = 200;
const LIST_TTL = 60 * 1000;

/**
 * Every custom dashboard, by name.
 *
 * @returns Query options.
 */
export function dashboardsQuery() {
	return {
		queryKey: ['dashboards'] as const,
		queryFn: () =>
			unwrap(api.GET('/api/v1/dashboards', { params: { query: { limit: DASHBOARD_LIST_LIMIT } } })),
		staleTime: LIST_TTL
	};
}

/**
 * One dashboard's definition, for the editor.
 *
 * @param id - Dashboard UUID.
 * @returns Query options.
 */
export function dashboardQuery(id: string) {
	return {
		queryKey: ['dashboard', id] as const,
		queryFn: () =>
			unwrap(
				api.GET('/api/v1/dashboards/{dashboard_uuid}', { params: { path: { dashboard_uuid: id } } })
			),
		...FORM_RECORD
	};
}

/**
 * Milliseconds between refreshes of a view: the override, else the dashboard's own.
 *
 * @param data - The last answer, if any.
 * @param overrideMs - A kiosk `refresh`, or null.
 * @returns The interval.
 */
export function viewInterval(data: DashboardView | undefined, overrideMs: number | null): number {
	if (overrideMs !== null) return overrideMs;
	return data ? data.refresh_s * 1000 : REFRESH.list;
}

/**
 * One dashboard with every widget resolved and current values.
 *
 * @param id - Dashboard UUID.
 * @param overrideMs - A kiosk refresh interval, or null for the dashboard's `refresh_s`.
 * @param device - The device that a page for any device is open for, or null.
 * @returns Query options. The answer for another page or device does not stay until this one is there.
 */
export function dashboardViewQuery(
	id: string,
	overrideMs: number | null = null,
	device: string | null = null
) {
	return {
		queryKey: ['dashboard-view', id, device] as const,
		queryFn: () =>
			unwrap(
				api.GET('/api/v1/dashboards/{dashboard_uuid}/view', {
					params: { path: { dashboard_uuid: id }, query: { device } }
				})
			),
		refetchInterval: (query: { state: { data: DashboardView | undefined } }) =>
			viewInterval(query.state.data, overrideMs)
	};
}

/**
 * One section with what a reader ticked in a list, as a page that is not saved (E.81).
 *
 * @param kind - The kind of the section.
 * @param ids - The UUIDs of the devices or the interfaces.
 * @returns Query options. The answer for another choice does not stay until this one is there.
 */
export function togetherQuery(kind: Together, ids: readonly string[]) {
	const body = { ...draftWith(kind, ids), name: 'together' };
	return {
		queryKey: ['together', kind, ids] as const,
		// Each preview has a new ID. The section must stay the same one at a refresh (E.63 #8), so its page keeps one.
		queryFn: async ({ signal }: { signal: AbortSignal }) => ({
			...(await unwrap(api.POST('/api/v1/dashboards/preview', { body, signal }))),
			dashboard_id: 'together'
		}),
		refetchInterval: (query: { state: { data: DashboardView | undefined } }) =>
			viewInterval(query.state.data, null)
	};
}

/** What a new page starts from: a standard page, or another custom page. */
export type Start =
	{ copy: 'overview' | 'device' } | { copy: 'site'; site: string } | { from: string };

/**
 * Read what a new page starts from.
 *
 * @param params - The address: `copy`, with `site` for a site's page, or `from`.
 * @returns The start; null for an empty page.
 */
export function startOf(params: Pick<URLSearchParams, 'get'>): Start | null {
	const [copy, site, from] = ['copy', 'site', 'from'].map((name) => params.get(name));
	if (from) return { from };
	if (copy === 'overview' || copy === 'device') return { copy };
	return copy === 'site' && site ? { copy, site } : null;
}

/**
 * The page that a new one starts from, with a name of its own (E.61 #18).
 *
 * @param start - A standard page, or a custom one.
 * @returns Query options; the data is a draft with every section.
 */
export function startQuery(start: Start | null) {
	return {
		queryKey: ['page-start', start] as const,
		queryFn: async (): Promise<Draft> => {
			if (start === null) return newDraft();
			if ('from' in start) {
				const path = { dashboard_uuid: start.from };
				const d = await unwrap(
					api.GET('/api/v1/dashboards/{dashboard_uuid}', { params: { path } })
				);
				return { ...fromDefinition(d), name: `${d.name.slice(0, LIMITS.name - 6)}, copy` };
			}
			const params = {
				path: { page: start.copy },
				query: 'site' in start ? { site: start.site } : {}
			};
			const d = await unwrap(api.GET('/api/v1/dashboards/templates/{page}', { params }));
			const { name, description, refresh_s, about, widgets } = d;
			return { name, description, refresh_s, about, widgets: widgets ?? [] };
		},
		...FORM_RECORD,
		staleTime: Infinity
	};
}
