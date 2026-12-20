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
import type { Tier } from '#lib/format/tiers.ts';
import { names } from './bodies.ts';

/** The annotation form's inputs. */
export interface AnnotationDraft {
	/** The mark; blank is not marked (E.42). */
	interest: Tier | '';
	sticky: boolean;
	wan_circuit: boolean;
	/** Off the WAN page, whatever a keyword says (E.48). */
	not_wan_circuit: boolean;
	carrier: string;
	carrier_circuit_id: string;
	enterprise_circuit_id: string;
	/** One of vakr's types, hirdir's own text, or blank. */
	circuit_type: string;
	port_mbps: string;
	down_mbps: string;
	up_mbps: string;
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
		interest: a.interest ?? '',
		sticky: a.sticky,
		wan_circuit: a.wan_circuit,
		not_wan_circuit: a.not_wan_circuit,
		carrier: a.carrier ?? '',
		carrier_circuit_id: a.carrier_circuit_id ?? '',
		enterprise_circuit_id: a.enterprise_circuit_id ?? '',
		circuit_type: a.circuit_type ?? '',
		port_mbps: String(a.port_mbps ?? ''),
		down_mbps: String(a.down_mbps ?? ''),
		up_mbps: String(a.up_mbps ?? ''),
		capacity_override_bps: String(a.capacity_override_bps ?? ''),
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
 * Check a circuit's rate or port speed before sending it (E.41).
 *
 * @param text - Megabits per second, or blank.
 * @returns Why it is not a rate, or `null`.
 */
export function mbpsProblem(text: string): string | null {
	const t = text.trim();
	const rate = Number(t);
	const ok = /^\d*\.?\d{0,2}$/.test(t) && rate >= 0.01 && rate <= 10_000_000;
	return t === '' || ok ? null : '0.01 to 10,000,000 Mb/s, with two decimals at most.';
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
		if (typeof v !== 'string') return v;
		if (key === 'tags') return names(v);
		if (key === 'comment') return v.trim();
		if (key.endsWith('bps')) return v.trim() === '' ? null : Number(v.trim());
		return v.trim() === '' ? null : v.trim();
	};
	const body: Record<string, unknown> = { version };
	for (const key of Object.keys(d) as (keyof AnnotationDraft)[]) {
		const now = value(key, d);
		if (JSON.stringify(now) !== JSON.stringify(value(key, before))) body[key] = now;
	}
	return body as AnnotationPatch;
}
