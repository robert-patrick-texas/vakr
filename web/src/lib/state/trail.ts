/**
 * The list that a person came from, so that Previous and Next go through it in its order (UI-017;
 * Appendix E.62 #21).
 *
 * A list notes itself in the browser's tab when a row of it is opened: its name, its address, and its
 * rows in the order on the screen. The page of a device or an interface finds itself in it. Nothing is
 * sent to vakr. The note is left out where the browser blocks its storage.
 *
 * A page has the two buttons only when it was opened from the list, or by one of them. So the list also
 * notes which row was opened, and the page then notes its own entry in the browser's history. A search or a
 * typed address makes another entry, and that one has no buttons. Back and a reload keep the entry. A browser
 * without the Navigation API can't tell entries apart: there every page in the list has the buttons.
 *
 * @example
 * ```ts
 * stepsAt('device', id); // { label: 'Worst first at Depot', place: 3, count: 47, before, after }
 * ```
 *
 * @packageDocumentation
 */

/** What a list holds. */
export type TrailKind = 'device' | 'interface';

/** One row of a list: its UUID and its name. */
export type TrailRow = readonly [id: string, name: string];

/** A list as a person saw it. */
export interface Trail {
	/** Such as `Worst first at Depot`. */
	label: string;
	/** The list's own address. */
	href: string;
	rows: readonly TrailRow[];
}

/** A list as the browser's tab keeps it. */
interface Noted extends Trail {
	/** The row that was opened, until its page is there. */
	to: string | null;
	/** The entries of the browser's history that came from this list. */
	entries: string[];
}

/** Where a page stands in the list. */
export interface TrailStep {
	label: string;
	href: string;
	/** From 1. */
	place: number;
	count: number;
	before: TrailRow | null;
	after: TrailRow | null;
}

/** Rows that a list notes at most (E.62). */
export const TRAIL_ROWS = 500;

/** Entries of the history that a list notes at most. */
const ENTRIES = 100;

const key = (kind: TrailKind) => `vakr.trail.${kind}`;

/**
 * Read the noted list.
 *
 * @param kind - What it holds.
 * @returns The list; null without one.
 */
function noted(kind: TrailKind): Noted | null {
	try {
		return JSON.parse(sessionStorage.getItem(key(kind)) ?? 'null') as Noted | null;
	} catch {
		return null;
	}
}

/**
 * Keep a list in the browser's tab.
 *
 * @param kind - What it holds.
 * @param list - The list.
 */
function keep(kind: TrailKind, list: Noted): void {
	try {
		sessionStorage.setItem(key(kind), JSON.stringify(list));
	} catch {
		// Storage is blocked or full: the page then has no Previous and no Next.
	}
}

/**
 * The page's own entry in the browser's history.
 *
 * @returns Its key, the same after a reload; null where the browser has no Navigation API.
 */
const entry = (): string | null => globalThis.navigation?.currentEntry?.key ?? null;

/**
 * Note a list, in place of the one noted before, as a row of it is opened.
 *
 * @param kind - What the list holds.
 * @param trail - The list.
 * @param to - The UUID of the row.
 */
export function noteTrail(kind: TrailKind, trail: Trail, to: string): void {
	keep(kind, { ...trail, rows: trail.rows.slice(0, TRAIL_ROWS), to, entries: [] });
}

/**
 * Note that Previous or Next was pressed.
 *
 * @param kind - What the page shows.
 * @param to - The UUID of the row that opens.
 */
export function noteStep(kind: TrailKind, to: string): void {
	const list = noted(kind);
	if (list) keep(kind, { ...list, to });
}

/**
 * Go to another entry of the history that shows the same page, such as after a range was picked on a graph
 * (E.77). A page that has Previous and Next keeps them there, also after a reload.
 *
 * @param kind - What the page shows.
 * @param id - Its UUID.
 * @param go - Goes to the entry; settles once it is there.
 */
export async function keepSteps(
	kind: TrailKind,
	id: string,
	go: () => Promise<void>
): Promise<void> {
	const listed = stepsAt(kind, id) !== null;
	await go();
	const [list, here] = [noted(kind), entry()];
	if (!listed || !list || here === null || list.entries.includes(here)) return;
	keep(kind, { ...list, entries: [...list.entries, here].slice(-ENTRIES) });
}

/**
 * Tell whether this page was opened from the list, and note its entry in the history.
 *
 * @param kind - What the page shows.
 * @param list - The noted list.
 * @param id - The page's UUID.
 * @returns True for a row that was opened, on that entry of the history.
 */
function cameFrom(kind: TrailKind, list: Noted, id: string): boolean {
	const here = entry();
	if (here === null || list.entries.includes(here)) return true;
	const opened = list.to === id;
	if (list.to !== null)
		keep(kind, {
			...list,
			to: null,
			entries: opened ? [...list.entries, here].slice(-ENTRIES) : list.entries
		});
	return opened;
}

/**
 * Find a page in the list that a person came from.
 *
 * @param kind - What the page shows.
 * @param id - Its UUID.
 * @returns Its place and its neighbors; null when it is in no noted list.
 */
export function stepsAt(kind: TrailKind, id: string): TrailStep | null {
	const list = noted(kind);
	const at = list?.rows.findIndex(([row]) => row === id) ?? -1;
	if (!list || at < 0 || !cameFrom(kind, list, id)) return null;
	const { label, href, rows } = list;
	return {
		label,
		href,
		place: at + 1,
		count: rows.length,
		before: rows[at - 1] ?? null,
		after: rows[at + 1] ?? null
	};
}

/**
 * Make an attachment for a list: a press on a link to one of its rows notes the list.
 *
 * @param kind - What the list holds.
 * @param trail - Gives the list as it stands at that moment.
 * @returns The attachment.
 */
export function leavesTrail(
	kind: TrailKind,
	trail: () => Trail
): (list: HTMLElement) => () => void {
	const path = kind === 'device' ? '/devices/' : '/interfaces/';
	return (list) => {
		const pressed = (event: MouseEvent) => {
			// With one of these keys the row opens in another tab, and this one stays in the list.
			if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
			const href = (event.target as Element).closest('a')?.getAttribute('href');
			if (href?.startsWith(path))
				noteTrail(kind, trail(), href.slice(path.length).split(/[/?#]/)[0] ?? '');
		};
		// Before the router acts on the press.
		list.addEventListener('click', pressed, { capture: true });
		return () => list.removeEventListener('click', pressed, { capture: true });
	};
}
