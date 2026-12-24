/**
 * The list that a person came from, so that Previous and Next go through it in its order (UI-017;
 * Appendix E.62 #21).
 *
 * A list notes itself in the browser's tab when a row of it is opened: its name, its address, and its
 * rows in the order on the screen. The page of a device or an interface finds itself in it. Nothing is
 * sent to vakr. A page that was opened another way is in no noted list, and has no such buttons. The
 * note is left out where the browser blocks its storage.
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

const key = (kind: TrailKind) => `vakr.trail.${kind}`;

/**
 * Note a list, in place of the one noted before.
 *
 * @param kind - What the list holds.
 * @param trail - The list.
 */
export function noteTrail(kind: TrailKind, trail: Trail): void {
	try {
		const rows = trail.rows.slice(0, TRAIL_ROWS);
		sessionStorage.setItem(key(kind), JSON.stringify({ ...trail, rows }));
	} catch {
		// Storage is blocked or full: the page then has no Previous and no Next.
	}
}

/**
 * Find a page in the list that a person came from.
 *
 * @param kind - What the page shows.
 * @param id - Its UUID.
 * @returns Its place and its neighbors; null when it is in no noted list.
 */
export function stepsAt(kind: TrailKind, id: string): TrailStep | null {
	try {
		const trail = JSON.parse(sessionStorage.getItem(key(kind)) ?? 'null') as Trail | null;
		const at = trail?.rows.findIndex(([row]) => row === id) ?? -1;
		if (!trail || at < 0) return null;
		const { label, href, rows } = trail;
		return {
			label,
			href,
			place: at + 1,
			count: rows.length,
			before: rows[at - 1] ?? null,
			after: rows[at + 1] ?? null
		};
	} catch {
		return null;
	}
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
			const link = (event.target as Element).closest('a');
			if (link?.getAttribute('href')?.startsWith(path)) noteTrail(kind, trail());
		};
		// Before the router acts on the press.
		list.addEventListener('click', pressed, { capture: true });
		return () => list.removeEventListener('click', pressed, { capture: true });
	};
}
