/**
 * Drafts and change bodies of the site and region forms (META-006, META-014, E.37, E.41, DB-003).
 *
 * A draft is what the form's inputs hold, all text; the region that a site
 * or another region is in is named by its UUID. A create body leaves blank
 * fields out; a change body (`PATCH`) carries the version the form opened
 * and only the fields the admin changed, with `null` for an emptied field,
 * so a field nobody touched never counts as a change to a record a file
 * manages. Refusals are read with `refusalOf` from `edit-forms.ts`.
 *
 * @example
 * ```ts
 * patchBody(SITE_FIELDS, { ...draft, region: '' }, draft, 2); // { version: 2, region: null }
 * ```
 *
 * @packageDocumentation
 */
import type { RegionRecordOut, SiteRecordOut } from '#lib/api/types.ts';

export const SITE_FIELDS = ['name', 'code', 'region', 'time_zone', 'description'] as const;
export const REGION_FIELDS = ['name', 'code', 'parent', 'description'] as const;
export type SiteField = (typeof SITE_FIELDS)[number];
export type RegionField = (typeof REGION_FIELDS)[number];
/** A stored site or region, as its record endpoint and every write answer it. */
export type PlaceRecord = SiteRecordOut | RegionRecordOut;
/** A form's inputs, all text. */
export type Draft<F extends string> = Record<F, string>;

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

/**
 * The value a field sends: trimmed, blank as `null` (the description as `''`).
 *
 * @param field - The field.
 * @param text - Its input.
 * @returns The JSON value.
 */
function sent(field: string, text: string): string | null {
	const trimmed = text.trim();
	if (field === 'description') return trimmed;
	return trimmed === '' ? null : trimmed;
}

/**
 * The body that adds a record: blank fields are left out.
 *
 * @param fields - The form's fields.
 * @param d - The draft.
 * @returns The `POST` body.
 */
export function createBody<F extends string>(
	fields: readonly F[],
	d: Draft<F>
): { name: string } & Partial<Draft<F>> {
	const filled = fields.map((f) => [f, sent(f, d[f])] as const).filter(([, value]) => value);
	return { name: '', ...Object.fromEntries(filled) } as { name: string } & Partial<Draft<F>>;
}

/**
 * The body that changes a record: the version and every field the admin changed.
 *
 * @param fields - The form's fields.
 * @param d - The draft now.
 * @param before - The draft as the form opened it.
 * @param version - The version the form opened (DB-003).
 * @returns The `PATCH` body.
 */
export function patchBody<F extends string>(
	fields: readonly F[],
	d: Draft<F>,
	before: Draft<F>,
	version: number
): { version: number } & Partial<Record<F, string | null>> {
	const changed = fields
		.filter((f) => sent(f, d[f]) !== sent(f, before[f]))
		.map((f) => [f, sent(f, d[f])] as const);
	return { version, ...Object.fromEntries(changed) } as { version: number } & Partial<
		Record<F, string | null>
	>;
}
