/**
 * The sections of an answer in the shape that the grid draws (Appendix E.63 #5).
 *
 * @packageDocumentation
 */
import type { DashboardView } from '#lib/api/types.ts';
import type { Placed } from './SectionGrid.svelte';

/**
 * Place the sections of a page's answer.
 *
 * @param view - The answer.
 * @returns One entry for each section, in order.
 */
export function placedSections(view: DashboardView): Placed[] {
	return view.widgets.map((w, number) => ({
		key: String(number),
		number,
		title: w.title,
		kind: w.kind ?? 'unknown',
		half: w.width === 'half',
		view: w
	}));
}
