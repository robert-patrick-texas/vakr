/**
 * Drafts and change bodies of the site form (META-006, E.37, DB-003).
 *
 * A draft is what the form's inputs hold, all text. A create body leaves
 * blank fields out; a change body (`PATCH`) carries the version the form
 * opened and only the fields the admin changed, with `null` for an emptied
 * field, so a field nobody touched never counts as a change to a site a
 * file manages. An emptied code returns to the name in capitals. Refusals
 * are read with `refusalOf` from `edit-forms.ts`.
 *
 * @example
 * ```ts
 * toSitePatch({ ...draft, region: '' }, draft, 2); // { version: 2, region: null }
 * ```
 *
 * @packageDocumentation
 */
import type { SiteCreate, SitePatch, SiteRecordOut } from '#lib/api/types.ts';

export const SITE_FIELDS = ['name', 'code', 'region', 'time_zone', 'description'] as const;
export type SiteField = (typeof SITE_FIELDS)[number];
/** The site form's inputs, all text. */
export type SiteDraft = Record<SiteField, string>;

/**
 * A blank site.
 *
 * @returns The draft.
 */
export function emptySite(): SiteDraft {
	return { name: '', code: '', region: '', time_zone: '', description: '' };
}

/**
 * The draft of a stored site.
 *
 * @param r - The record.
 * @returns The draft.
 */
export function siteDraft(r: SiteRecordOut): SiteDraft {
	return {
		name: r.name,
		code: r.code,
		region: r.region ?? '',
		time_zone: r.time_zone ?? '',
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
function sent(field: SiteField, text: string): string | null {
	const trimmed = text.trim();
	if (field === 'description') return trimmed;
	return trimmed === '' ? null : trimmed;
}

/**
 * The body that adds a site: blank fields are left out.
 *
 * @param d - The draft.
 * @returns The `POST /api/v1/sites` body.
 */
export function toSiteCreate(d: SiteDraft): SiteCreate {
	const body: Record<string, string> = {};
	for (const field of SITE_FIELDS) {
		const value = sent(field, d[field]);
		if (value) body[field] = value;
	}
	return { ...body, name: d.name.trim() } as SiteCreate;
}

/**
 * The body that changes a site: the version and every field the admin changed.
 *
 * @param d - The draft now.
 * @param before - The draft as the form opened it.
 * @param version - The version the form opened (DB-003).
 * @returns The `PATCH` body.
 */
export function toSitePatch(d: SiteDraft, before: SiteDraft, version: number): SitePatch {
	const body: Record<string, unknown> = { version };
	for (const field of SITE_FIELDS) {
		const now = sent(field, d[field]);
		if (now !== sent(field, before[field])) body[field] = now;
	}
	return body as SitePatch;
}
