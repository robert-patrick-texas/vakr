/**
 * The sections of an answer in the shape that the grid draws (Appendix E.63 #5).
 *
 * @packageDocumentation
 */
import type { DashboardView, WidgetView } from '#lib/api/types.ts';

/** A section in its place. */
export interface Placed {
	/** Its own key, which it keeps when it moves. */
	key: string;
	/** Its place in the page's answer, from 0. */
	number: number;
	title: string;
	kind: string;
	half: boolean;
	/** What it shows; null while there is no answer for it. */
	view: WidgetView | null;
	/** The editor took it off the page: only its place is left (E.63 #11). */
	gone?: boolean;
}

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
