/**
 * Drafts and change bodies of the interface annotation form (META-007, META-011, META-013, DB-003).
 *
 * A draft is what the form's inputs hold: flags, and text for the rest, with
 * tags typed as comma-separated names. The change body (`PATCH`) carries the
 * version the form opened and only the fields the admin changed, with `null`
 * for a field emptied, so a field nobody touched never counts as a change to
 * a record a file manages. Refusals are read with `refusalOf` from
 * `edit-forms.ts`.
 *
 * @example
 * ```ts
 * toAnnotationPatch({ ...draft, sticky: true }, draft, 2); // { version: 2, sticky: true }
 * ```
 *
 * @packageDocumentation
 */
import type { AnnotationOut, AnnotationPatch } from '#lib/api/types.ts';
import { names } from './edit-forms.ts';

/** The annotation form's inputs. */
export interface AnnotationDraft {
	interest: 'primary' | 'secondary';
	sticky: boolean;
	wan_circuit: boolean;
	carrier: string;
	carrier_circuit_id: string;
	contracted_bps: string;
	capacity_override_bps: string;
	tags: string;
	comment: string;
}

/**
 * The draft of a stored annotation.
 *
 * @param a - The annotation.
 * @returns The draft.
 */
export function annotationDraft(a: AnnotationOut): AnnotationDraft {
	return {
		interest: a.interest,
		sticky: a.sticky,
		wan_circuit: a.wan_circuit,
		carrier: a.carrier ?? '',
		carrier_circuit_id: a.carrier_circuit_id ?? '',
		contracted_bps: a.contracted_bps === null ? '' : String(a.contracted_bps),
		capacity_override_bps: a.capacity_override_bps === null ? '' : String(a.capacity_override_bps),
		tags: a.tags.join(', '),
		comment: a.comment
	};
}

/**
 * Check a rate input before sending it.
 *
 * @param text - Bits per second, or blank.
 * @returns Why it is not a rate, or `null`.
 */
export function rateProblem(text: string): string | null {
	const t = text.trim();
	return t === '' || /^[1-9]\d{0,18}$/.test(t) ? null : 'Whole bits per second, at least 1.';
}

/**
 * The body that changes an annotation: the version and every field the admin changed.
 *
 * @param d - The draft now.
 * @param before - The draft as the form opened it.
 * @param version - The version the form opened (DB-003).
 * @returns The `PATCH` body.
 */
export function toAnnotationPatch(
	d: AnnotationDraft,
	before: AnnotationDraft,
	version: number
): AnnotationPatch {
	const value = (key: keyof AnnotationDraft, draft: AnnotationDraft): unknown => {
		const v = draft[key];
		if (typeof v !== 'string' || key === 'interest') return v;
		if (key === 'tags') return names(v);
		if (key === 'comment') return v.trim();
		if (key.endsWith('_bps')) return v.trim() === '' ? null : Number(v.trim());
		return v.trim() === '' ? null : v.trim();
	};
	const body: Record<string, unknown> = { version };
	for (const key of Object.keys(d) as (keyof AnnotationDraft)[]) {
		const now = value(key, d);
		if (JSON.stringify(now) !== JSON.stringify(value(key, before))) body[key] = now;
	}
	return body as AnnotationPatch;
}
