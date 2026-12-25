/**
 * Names beside the marks of a plot, and the devices of a site together (Appendix E.63 #15, #16).
 *
 * @packageDocumentation
 */
import type { DelayRow } from '#lib/api/types.ts';
import { byPlace } from './marks.ts';
import { placeLabels, type Label } from './scale.ts';

/** A mark that may have a name beside it. */
export interface Named {
	row: Pick<DelayRow, 'device_id' | 'name'>;
	x: number;
	y: number;
	/** The mark is what a person looks for, so its name counts. */
	named: boolean;
}

/** Room that a name needs at the right of its mark. */
const ROOM = 170;
/** Marks nearer to each other than this cover each other, so one name speaks for them. */
const NEXT = 6;

/**
 * Name each device once, beside its first mark that counts, where there is room.
 *
 * Marks that cover each other have one name, which says how many more stand there.
 *
 * @param marks - The marks, the most important first.
 * @param width - The width of the drawing.
 * @param gap - The space between a mark and its name.
 * @param short - Writes a name without what all of them share.
 * @returns The names that cover no other one.
 */
export function nameMarks(
	marks: readonly Named[],
	width: number,
	gap: number,
	short: (name: string) => string = (name) => name
): Label[] {
	const seen = new Set<string>();
	const at = new Map<string, Label & { others: number }>();
	for (const { row, x, y, named } of marks) {
		if (!named || seen.has(row.device_id)) continue;
		seen.add(row.device_id);
		const spot = `${Math.round(x / NEXT)} ${Math.round(y / NEXT)}`;
		const first = at.get(spot);
		if (first) {
			first.others += 1;
			continue;
		}
		const left = x > width - ROOM;
		at.set(spot, {
			key: row.device_id,
			x: x + (left ? -gap : gap),
			y: y + 4,
			text: short(row.name),
			whole: row.name,
			anchor: left ? 'end' : 'start',
			at: x,
			others: 0
		});
	}
	const texts = [...at.values()].map(({ others, ...l }) =>
		others > 0 ? { ...l, text: `${l.text} and ${others} more` } : l
	);
	return placeLabels(
		texts,
		width,
		marks.map(({ x, y }) => [x, y])
	);
}

/** The key of the devices that have no site. */
export const NO_SITE = 'none';

/**
 * Put the devices of each site together, in the order of their places.
 *
 * @param rows - The devices.
 * @param alone - Give each device a place of its own: the map of one site.
 * @returns The key and the devices of each place.
 */
export function atPlaces(rows: readonly DelayRow[], alone: boolean): [string, DelayRow[]][] {
	const found = Map.groupBy(byPlace(rows), (r) => (alone ? r.device_id : (r.site_id ?? NO_SITE)));
	return [...found];
}
