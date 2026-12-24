/**
 * Why an order was not saved, in words (DB-003, META-008, MPOS-003; Appendix E.62 #17).
 *
 * @example
 * ```ts
 * orderRefusal(error, (id) => names.get(id)); // 'Somebody else changed the order of core1. …'
 * ```
 *
 * @packageDocumentation
 */
import { ApiFailure } from '#lib/api/errors.ts';
import { refusalOf } from '#lib/inventory/edit-forms.ts';

/** Names that the notice writes out. */
const NAMED = 5;

/**
 * Say why a change of the order was refused.
 *
 * @param error - What the request threw.
 * @param nameOf - Names a row by its UUID.
 * @returns One or two sentences, with the rows that somebody else changed.
 */
export function orderRefusal(error: unknown, nameOf: (id: string) => string | undefined): string {
	const refusal = refusalOf(error, 'order');
	const others = Object.keys(refusal.fields)
		.filter((field) => field.startsWith('seen.'))
		.map((field) => nameOf(field.slice('seen.'.length)) ?? 'a row that is gone');
	if (others.length > 0) {
		const more = others.length - NAMED;
		const names = [...others.slice(0, NAMED), ...(more > 0 ? [`${more} more`] : [])];
		const listed = new Intl.ListFormat('en').format(names);
		return (
			`Somebody else changed the order of ${listed} since you began. ` +
			'The list shows their order now: make your move again if you still want it.'
		);
	}
	if (error instanceof ApiFailure && error.kind === 'forbidden')
		return "Your role can't change the order.";
	const reasons = Object.values(refusal.fields);
	return [...new Set([refusal.summary, ...reasons])].join(' ');
}
