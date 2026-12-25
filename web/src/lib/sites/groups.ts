/**
 * The devices of one site as a list that folds (UI-005, UI-009; Appendix E.62 #10 and #12).
 *
 * Up to 30 devices are one list. With more, the devices in trouble come first, and more than five of
 * one kind with the same fault are one line. The key devices with no trouble follow, and then one
 * closed line for each kind. The devices that nobody polls stand last, in lines of their own: they are in
 * no trouble, and nobody knows that they are OK. A closed line says how many it holds, so nothing is hidden
 * without a word.
 *
 * @example
 * ```ts
 * folded(rows, 'worst', ''); // [{ key: 'trouble 0', title: null, rows: […] }, …]
 * ```
 *
 * @packageDocumentation
 */
import type { DeviceRow } from '#lib/api/types.ts';

/** Devices of a site that stand in one list. */
export const ONE_LIST = 30;
/** More devices than this of one kind with one fault are one line. */
export const MANY_OF_A_KIND = 5;
/** Devices that an open line shows, and how many more each press adds. */
export const SHOWN_AT_ONCE = 25;
/** The words for a device whose kind nobody knows, as the sites at a glance say it (E.60 #17). */
export const NO_KIND = 'Kind not known';

/** The three orders of the list. */
export const SITE_SORTS = [
	['worst', 'Worst first'],
	['ours', 'Our order'],
	['name', 'Name']
] as const;
export type SiteSort = (typeof SITE_SORTS)[number][0];

/** A part of the list. */
export interface DeviceGroup {
	key: string;
	/** What a line that opens says; null for devices that stand in the list themselves. */
	title: string | null;
	/** A few words above devices that stand in the list themselves. */
	heading: string | null;
	rows: DeviceRow[];
}

const names = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });

/**
 * Compare two devices by name, with numbers by their value: access2 before access10.
 *
 * @param a - A device.
 * @param b - Another one.
 * @returns Less than 0 when `a` comes first.
 */
export const byName = (a: DeviceRow, b: DeviceRow): number => names.compare(a.name, b.name);

/**
 * Compare two devices by our order: key devices, then the number, then the name (E.60 #22).
 *
 * @param a - A device.
 * @param b - Another one.
 * @returns Less than 0 when `a` comes first.
 */
export function byOurOrder(a: DeviceRow, b: DeviceRow): number {
	const number = (r: DeviceRow) => r.place ?? Infinity;
	if (a.key_device !== b.key_device) return a.key_device ? -1 : 1;
	return number(a) === number(b) ? byName(a, b) : number(a) - number(b);
}

/**
 * Put the devices of a site in an order.
 *
 * @param rows - The devices, the worst first, as the API gives them.
 * @param sort - The order.
 * @returns A sorted copy.
 */
export function sorted(rows: readonly DeviceRow[], sort: SiteSort): DeviceRow[] {
	if (sort === 'worst') return [...rows];
	return [...rows].sort(sort === 'ours' ? byOurOrder : byName);
}

/**
 * Tell whether a device needs a look.
 *
 * @param row - The device.
 * @returns True in the Attention bucket.
 */
export const inTrouble = (row: DeviceRow): boolean => row.status.bucket === 'attention';

/**
 * Tell whether vakr leaves a device alone: it is disabled, retired or in maintenance.
 *
 * @param row - The device.
 * @returns True in the Offline bucket.
 */
export const notPolled = (row: DeviceRow): boolean => row.status.bucket === 'offline';

/**
 * Name the kind of a device.
 *
 * @param row - The device.
 * @returns Such as `switch`, or that nobody knows it.
 */
export const kindOf = (row: DeviceRow): string => row.kind ?? NO_KIND;

/**
 * Write some devices of a kind.
 *
 * @param n - How many.
 * @param kind - The kind.
 * @returns Such as `62 switches`, `1 router`, or `3 devices, kind not known`.
 */
export function kindText(n: number, kind: string): string {
	if (kind === NO_KIND) return `${n} ${n === 1 ? 'device' : 'devices'}, kind not known`;
	const word = kind.replaceAll('-', ' ');
	const plural = /(s|x|ch|sh)$/.test(word) ? 'es' : 's';
	return `${n} ${word}${n === 1 ? '' : plural}`;
}

/**
 * The devices in trouble: by name, and a line for many of one kind with one fault.
 *
 * @param rows - The devices in trouble, in the list's order.
 * @returns The parts, each state's lines after the devices before it.
 */
function troubleGroups(rows: readonly DeviceRow[]): DeviceGroup[] {
	const groups: DeviceGroup[] = [];
	const alone = (some: DeviceRow[]) => {
		const last = groups.at(-1);
		if (some.length === 0) return;
		if (last && last.title === null) last.rows.push(...some);
		else groups.push({ key: `trouble ${groups.length}`, title: null, heading: null, rows: some });
	};
	const states = [...Map.groupBy(rows, (r) => r.status.label)];
	// The worst state comes first in every order of the list; the sort keeps equal ones as they are.
	states.sort(([, [a]], [, [b]]) => (a?.status.severity ?? 0) - (b?.status.severity ?? 0));
	for (const [label, same] of states) {
		// A key device always stands under its own name.
		const kinds = Map.groupBy(
			same.filter((r) => !r.key_device),
			kindOf
		);
		const joined = [...kinds].filter(([, list]) => list.length > MANY_OF_A_KIND);
		const inLine = new Set(joined.flatMap(([, list]) => list));
		alone(same.filter((r) => !inLine.has(r)));
		for (const [kind, list] of joined) {
			const title = kindText(list.length, kind);
			groups.push({ key: `${label} ${kind}`, title, heading: null, rows: list });
		}
	}
	return groups;
}

/**
 * Cut the devices of a site into the parts of its list.
 *
 * @param rows - Every device of the site, the worst first.
 * @param sort - The order chosen.
 * @param find - Text to look for in the names and the addresses; empty for all.
 * @returns The parts, in order; empty when nothing matches.
 */
export function folded(rows: readonly DeviceRow[], sort: SiteSort, find: string): DeviceGroup[] {
	const text = find.trim().toLowerCase();
	const list = sorted(rows, sort).filter((r) =>
		`${r.name} ${r.address}`.toLowerCase().includes(text)
	);
	if (list.length === 0) return [];
	if (rows.length <= ONE_LIST) return [{ key: 'all', title: null, heading: null, rows: list }];
	const calm = list.filter((r) => !inTrouble(r) && !notPolled(r));
	const key = calm.filter((r) => r.key_device);
	const groups = troubleGroups(list.filter(inTrouble));
	if (key.length > 0)
		groups.push({ key: 'key', title: null, heading: 'Key devices, no trouble', rows: key });
	const kinds = [
		...Map.groupBy(
			calm.filter((r) => !r.key_device),
			kindOf
		)
	];
	kinds.sort(([a], [b]) => Number(a === NO_KIND) - Number(b === NO_KIND) || names.compare(a, b));
	for (const [kind, some] of kinds)
		groups.push({
			key: `calm ${kind}`,
			title: kindText(some.length, kind),
			heading: null,
			rows: some
		});
	// The device list has them by severity, so Maintenance and Disabled keep one order.
	for (const [label, some] of Map.groupBy(list.filter(notPolled), (r) => r.status.label))
		groups.push({
			key: `offline ${label}`,
			title: `${some.length} ${some.length === 1 ? 'device' : 'devices'}`,
			heading: null,
			rows: some
		});
	return groups;
}

/**
 * Put new values into a list whose order is held: no row moves, and a device that left is left out.
 *
 * @param held - The parts as they stood.
 * @param rows - The devices of the newest answer.
 * @param keep - Devices that stay even when they left, for somebody types in a box of them.
 * @returns The same parts with the new rows.
 */
export function refreshed(
	held: readonly DeviceGroup[],
	rows: readonly DeviceRow[],
	keep: readonly (string | null)[] = []
): DeviceGroup[] {
	const now = new Map(rows.map((r) => [r.device_id, r]));
	const renewed = (r: DeviceRow) => now.get(r.device_id) ?? (keep.includes(r.device_id) ? [r] : []);
	return held.map((g) => ({ ...g, rows: g.rows.flatMap(renewed) }));
}

/**
 * Tell whether two lists show the same devices in the same parts and order.
 *
 * @param a - A list.
 * @param b - Another one.
 * @returns True when nothing would move.
 */
export function sameOrder(a: readonly DeviceGroup[], b: readonly DeviceGroup[]): boolean {
	const places = (groups: readonly DeviceGroup[]) =>
		groups.map((g) => `${g.key}:${g.rows.map((r) => r.device_id).join()}`).join(';');
	return places(a) === places(b);
}
