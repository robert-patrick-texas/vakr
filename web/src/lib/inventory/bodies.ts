/**
 * The request bodies of the inventory forms, from their drafts (27.4, META-006, META-014, DB-003).
 *
 * A draft is what a form's inputs hold, all text. A create body leaves
 * blank fields out; a change body (`PATCH`) carries the version the form
 * opened and only the fields the admin changed, with `null` for an emptied
 * field, so a field nobody touched never counts as a change to a record a
 * file manages.
 *
 * @example
 * ```ts
 * patchBody(['name', 'region'], { ...draft, region: '' }, draft, 2); // { version: 2, region: null }
 * ```
 *
 * @packageDocumentation
 */

/** A form's inputs, all text. */
export type Draft<F extends string> = Record<F, string>;

/** Fields typed as comma-separated names. */
const LISTS = new Set(['tags', 'groups']);
/** Fields that are empty text when blank, never `null`. */
const TEXTS = new Set(['comment', 'description']);

/**
 * Split a comma-separated list of names.
 *
 * @param text - Such as `wan, edge`.
 * @returns The names, trimmed, without blanks.
 */
export function names(text: string): string[] {
	return text
		.split(',')
		.map((n) => n.trim())
		.filter((n) => n !== '');
}

/**
 * The value a field sends: lists as arrays, and blank as `null`, or as `''` for free text.
 *
 * @param field - The field.
 * @param text - Its input.
 * @returns The JSON value.
 */
function sent(field: string, text: string): string | string[] | null {
	if (LISTS.has(field)) return names(text);
	const trimmed = text.trim();
	return trimmed === '' && !TEXTS.has(field) ? null : trimmed;
}

/**
 * The body that adds a record: blank fields are left out.
 *
 * @param fields - The form's fields.
 * @param draft - The draft.
 * @returns The `POST` body.
 */
export function createBody<Body, F extends string = string>(
	fields: readonly F[],
	draft: Draft<F>
): Body {
	const filled = fields.map((f) => [f, sent(f, draft[f])] as const).filter(([, v]) => v?.length);
	return Object.fromEntries(filled) as Body;
}

/**
 * The body that changes a record: the version and every field the admin changed.
 *
 * @param fields - The form's fields.
 * @param draft - The draft now.
 * @param before - The draft as the form opened it.
 * @param version - The version the form opened (DB-003).
 * @returns The `PATCH` body.
 */
export function patchBody<Body, F extends string = string>(
	fields: readonly F[],
	draft: Draft<F>,
	before: Draft<F>,
	version: number
): Body {
	const same = (f: F) => JSON.stringify(sent(f, draft[f])) === JSON.stringify(sent(f, before[f]));
	const changed = fields.filter((f) => !same(f)).map((f) => [f, sent(f, draft[f])] as const);
	return { version, ...Object.fromEntries(changed) } as Body;
}
