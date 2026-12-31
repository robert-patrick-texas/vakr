/**
 * What a graph of several devices says of those that are missing from it (UI-014, invariant 2; Appendix E.79).
 *
 * Each device has an answer of its own, so one that cannot be read hides no other. Its name stands in the
 * note: a line that is only missing would read as a device that nobody chose.
 *
 * @example
 * ```ts
 * deviceNotes(views, ['hou-acc-07']); // ['hou-acc-07: could not be read.']
 * ```
 *
 * @packageDocumentation
 */
import type { LatencyView } from '#lib/api/types.ts';
import { completenessNotes } from '#lib/state/page-state.ts';

/**
 * Say which devices are not drawn, or only in part, and why.
 *
 * @param views - The answers.
 * @param unread - The names of the devices without an answer.
 * @returns Each reason once, after the names of its devices; without names where it holds for all.
 */
export function deviceNotes(
	views: readonly Pick<LatencyView, 'device' | 'available' | 'reason' | 'truncated'>[],
	unread: readonly string[]
): string[] {
	const each = [
		...views.flatMap((v) => completenessNotes(v, 'graph').map((note) => [v.device, note] as const)),
		...unread.map((name) => [name, 'could not be read.'] as const)
	];
	return [...new Set(each.map(([, note]) => note))].map((note) => {
		const names = each.filter((one) => one[1] === note).map(([name]) => name);
		const all = names.length === views.length + unread.length;
		return all ? note : `${names.join(', ')}: ${note}`;
	});
}
