/**
 * Our order by hand: which numbers a move changes (UI-005, LIFE-007; Appendix E.62 #15 to #17).
 *
 * A row stands by its number, the lower first, and then the rows without a number by name. So a
 * moved row gets a number between its two neighbors where there is one. Else the rows from the first
 * place on get new numbers in steps of 10, as few of them as put every row in its place. The rows
 * behind them need none. A row moves only inside its band, because a number orders nothing else.
 *
 * @example
 * ```ts
 * numbersFor([row('b', null), row('a', null)], 'b'); // { b: 10 }
 * ```
 *
 * @packageDocumentation
 */

/** A row that a person can move. */
export interface Placeable {
	id: string;
	name: string;
	/** The rows among which its number counts. */
	band: string;
	number: number | null;
	/** Where vakr put a row without a number: it knows the names' order best. */
	rank?: number;
}

/** The step between two new numbers. */
export const STEP = 10;
/** The largest number on every way in (E.49 #13). */
export const LARGEST = 1_000_000;

const names = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });

/**
 * Tell whether rows stand as their numbers and names put them.
 *
 * @param rows - Rows of one band.
 * @returns True when no two neighbors stand the wrong way round.
 */
function stands(rows: readonly Placeable[]): boolean {
	return rows.every((row, i) => {
		const before = rows[i - 1];
		if (!before) return true;
		const a = before.number ?? Infinity;
		const b = row.number ?? Infinity;
		if (a !== b) return a < b;
		return before.rank !== undefined && row.rank !== undefined
			? before.rank < row.rank
			: names.compare(before.name, row.name) <= 0;
	});
}

/**
 * Move a row to another place in its band.
 *
 * @param rows - Every row, band by band.
 * @param id - The row.
 * @param place - Its new place in the band, from 0; a place outside is cut to the nearest.
 * @returns A copy in the new order; the same rows when the row is not there.
 */
export function moved<T extends Placeable>(rows: readonly T[], id: string, place: number): T[] {
	const row = rows.find((r) => r.id === id);
	if (!row) return [...rows];
	const others = rows.filter((r) => r.id !== id);
	const start = others.findIndex((r) => r.band === row.band);
	if (start < 0) return [...rows];
	const mates = others.filter((r) => r.band === row.band).length;
	others.splice(start + Math.max(0, Math.min(place, mates)), 0, row);
	return others;
}

/**
 * Find a number for one row between its neighbors.
 *
 * @param before - The number of the row before; -1 at the first place.
 * @param after - The number of the row after; null when that row has none, or there is none.
 * @returns A number that no neighbor has; undefined when there is no room.
 */
function between(before: number, after: number | null): number | undefined {
	const next = before < 0 ? STEP : Math.floor(before / STEP) * STEP + STEP;
	if (after === null) return next <= LARGEST ? next : undefined;
	if (after - before < 2) return undefined;
	return next < after ? next : before + Math.floor((after - before) / 2);
}

/**
 * Give the first rows new numbers in steps of 10.
 *
 * @param rows - The rows of one band.
 * @param count - How many rows get one.
 * @returns A copy of every row.
 */
const numbered = (rows: readonly Placeable[], count: number): Placeable[] =>
	rows.map((r, i) => (i < count ? { ...r, number: (i + 1) * STEP } : r));

/**
 * The numbers that a move changes.
 *
 * @param rows - The rows of one band in their new order, with the numbers they have now.
 * @param id - The row that was moved.
 * @returns Each row that gets another number, with it; `null` clears one.
 */
export function numbersFor(rows: readonly Placeable[], id: string): Record<string, number | null> {
	const place = rows.findIndex((r) => r.id === id);
	const row = rows[place];
	if (!row || stands(rows)) return {};
	const alone = (number: number | null) => {
		const next = rows.map((r) => (r.id === id ? { ...r, number } : r));
		return stands(next) ? { [id]: number } : null;
	};
	const before = place === 0 ? -1 : (rows[place - 1]?.number ?? null);
	const middle = before === null ? undefined : between(before, rows[place + 1]?.number ?? null);
	const one = alone(null) ?? (middle === undefined ? null : alone(middle));
	if (one) return one;
	// New numbers from the first place on, for as few rows as put every row in its place.
	const count = rows.findIndex((_, i) => stands(numbered(rows, i + 1))) + 1;
	const fresh = numbered(rows, count).slice(0, count);
	return Object.fromEntries(
		fresh.filter((r, i) => r.number !== rows[i]?.number).map((r) => [r.id, r.number])
	);
}

/**
 * The numbers that the page showed, which a request names so that nobody undoes another (E.56 #18).
 *
 * @param rows - Every row that the page shows, in order.
 * @param change - The numbers that change.
 * @param most - The most rows that a request may name.
 * @returns Each row's number: those that change, then those with a number, then the others.
 */
export function seenFor(
	rows: readonly Placeable[],
	change: Record<string, number | null>,
	most: number
): Record<string, number | null> {
	const rank = (r: Placeable) => (r.id in change ? 0 : r.number !== null ? 1 : 2);
	const first = [...rows].sort((a, b) => rank(a) - rank(b)).slice(0, most);
	return Object.fromEntries(first.map((r) => [r.id, r.number]));
}
