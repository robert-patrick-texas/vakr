/**
 * Query options for the records manual inventory edits start from (27.4, META-008).
 *
 * A region's, a site's or a device's editable record and an interface's annotation
 * carry their owner and `version`, so a form can say which file manages
 * a record and send the version its change is based on (DB-003). The page
 * reads them again like any other record, so its facts and counts stay
 * true; `OpenedForm` keeps the form on the version it opened.
 *
 * @example
 * ```ts
 * createQuery(() => deviceRecordQuery(id));
 * ```
 *
 * @packageDocumentation
 */
import { api, unwrap } from '#lib/api/client.ts';
import { FORM_RECORD, REFRESH } from './policy.ts';

/**
 * A device's editable record.
 *
 * @param id - Device UUID.
 * @returns Query options.
 */
export function deviceRecordQuery(id: string) {
	return {
		queryKey: ['device-record', id] as const,
		queryFn: () =>
			unwrap(
				api.GET('/api/v1/devices/{device_uuid}/record', {
					params: { path: { device_uuid: id } }
				})
			),
		...FORM_RECORD
	};
}

/**
 * An interface's annotation, vakr tags, and description tags.
 *
 * @param id - Interface UUID.
 * @returns Query options.
 */
export function annotationQuery(id: string) {
	return {
		queryKey: ['annotation', id] as const,
		queryFn: () =>
			unwrap(
				api.GET('/api/v1/interfaces/{interface_uuid}/annotation', {
					params: { path: { interface_uuid: id } }
				})
			),
		// As often as the interface's own facts, which stand above it.
		refetchInterval: REFRESH.detail,
		...FORM_RECORD
	};
}

/**
 * A site's editable record, with the number of devices that name it.
 *
 * @param id - Site UUID.
 * @returns Query options.
 */
export function siteRecordQuery(id: string) {
	return {
		queryKey: ['site-record', id] as const,
		queryFn: () =>
			unwrap(api.GET('/api/v1/sites/{site_uuid}', { params: { path: { site_uuid: id } } })),
		...FORM_RECORD
	};
}

/**
 * A region's editable record, with the numbers of sites and regions in use directly in it.
 *
 * @param id - Region UUID.
 * @returns Query options.
 */
export function regionRecordQuery(id: string) {
	return {
		queryKey: ['region-record', id] as const,
		queryFn: () =>
			unwrap(api.GET('/api/v1/regions/{region_uuid}', { params: { path: { region_uuid: id } } })),
		...FORM_RECORD
	};
}
