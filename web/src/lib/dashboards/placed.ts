/**
 * The sections of an answer in the shape that the grid draws (Appendix E.63 #5).
 *
 * @packageDocumentation
 */
import type { DashboardView, WidgetView } from '#lib/api/types.ts';

/** A section in its place. */
export interface Placed {
	/** Its own key, which it keeps when it moves: a reader's choices go with it. */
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
 * @returns One entry for each section, in order. A section has no ID, so its page, its kind, its title and
 * its drawing name it.
 */
export function placedSections(view: DashboardView): Placed[] {
	const seen = new Map<string, number>();
	const keyOf = (w: WidgetView) => {
		const name = JSON.stringify([view.dashboard_id, w.kind, w.title, 'look' in w ? w.look : '']);
		const nth = seen.get(name) ?? 0;
		seen.set(name, nth + 1);
		return `${name} ${nth}`;
	};
	return view.widgets.map((w, number) => ({
		key: keyOf(w),
		number,
		title: w.title,
		kind: w.kind ?? 'unknown',
		half: w.width === 'half',
		view: w
	}));
}
