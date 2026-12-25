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

/** What the API says of a device that moved to another site (E.60 #21). */
const ELSEWHERE = 'the device is not at this site';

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
	const seen = Object.entries(refusal.fields).filter(([field]) => field.startsWith('seen.'));
	if (seen.length > 0) {
		const listed = (some: typeof seen) => {
			const names = some.map(([field]) => nameOf(field.slice('seen.'.length)) ?? 'a row');
			const more = names.length - NAMED;
			return new Intl.ListFormat('en').format([
				...names.slice(0, NAMED),
				...(more > 0 ? [`${more} more`] : [])
			]);
		};
		const gone = seen.filter(([, why]) => why === ELSEWHERE);
		const changed = seen.filter(([, why]) => why !== ELSEWHERE);
		return [
			gone.length > 0 && `${listed(gone)} left this site since you began.`,
			changed.length > 0 &&
				`Somebody else changed the order of ${listed(changed)} since you began.`,
			'The list shows their order now: make your move again if you still want it.'
		]
			.filter(Boolean)
			.join(' ');
	}
	if (error instanceof ApiFailure && error.kind === 'forbidden')
		return "Your role can't change the order.";
	const reasons = Object.values(refusal.fields);
	return [...new Set([refusal.summary, ...reasons])].join(' ');
}
