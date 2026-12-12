/**
 * Fields and drafts of the site and region forms (META-006, META-014, E.37, E.41, DB-003).
 *
 * The region that a site or another region is in is named by its UUID.
 * `bodies.ts` makes the request bodies, and `refusalOf` in `edit-forms.ts`
 * reads refusals.
 *
 * @example
 * ```ts
 * siteDraft(record).region; // the region's UUID, or ''
 * ```
 *
 * @packageDocumentation
 */
import type { RegionRecordOut, SiteRecordOut } from '#lib/api/types.ts';
import type { Draft } from './bodies.ts';

export const SITE_FIELDS = ['name', 'code', 'region', 'time_zone', 'description'] as const;
export const REGION_FIELDS = ['name', 'code', 'parent', 'description'] as const;
export type SiteField = (typeof SITE_FIELDS)[number];
export type RegionField = (typeof REGION_FIELDS)[number];
/** A stored site or region, as its record endpoint and every write answer it. */
export type PlaceRecord = SiteRecordOut | RegionRecordOut;

/**
 * A blank record.
 *
 * @param fields - The form's fields.
 * @returns The draft.
 */
export function blank<F extends string>(fields: readonly F[]): Draft<F> {
	return Object.fromEntries(fields.map((f) => [f, ''])) as Draft<F>;
}

/**
 * The draft of a stored site.
 *
 * @param r - The record.
 * @returns The draft.
 */
export function siteDraft(r: SiteRecordOut): Draft<SiteField> {
	return {
		name: r.name,
		code: r.code ?? '',
		region: r.region?.id ?? '',
		time_zone: r.time_zone ?? '',
		description: r.description
	};
}

/**
 * The draft of a stored region.
 *
 * @param r - The record.
 * @returns The draft.
 */
export function regionDraft(r: RegionRecordOut): Draft<RegionField> {
	return {
		name: r.name,
		code: r.code ?? '',
		parent: r.parent?.id ?? '',
		description: r.description
	};
}
