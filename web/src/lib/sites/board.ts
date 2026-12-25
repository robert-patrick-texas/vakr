/**
 * The squares of a network of any size: which sites get a tile, and what stands in it (UI-008,
 * UI-011; Appendix E.62 #4 to #6).
 *
 * A site with no trouble is one square, in a row with the sites of its size. A site in trouble has a
 * tile: with up to 60 devices a square for each device, with more a bar for the whole site and a line
 * for each kind in trouble. Every square has the API's icon and a name, so no state is told by its
 * color alone.
 *
 * @example
 * ```ts
 * const board = siteBoard(answer.sites); // { hurt: [...], calm: [['few', [...]]] }
 * ```
 *
 * @packageDocumentation
 */
import type { KindCount, SiteSummary, StateCount, TroubleRow } from '#lib/api/types.ts';
import { isMaintenance, isUnknown } from './trouble.ts';

/** From this many devices on, a site is not a small one. */
export const DOZENS_FROM = 12;
/** The most devices that a tile draws one by one. */
export const DRAWN_ONE_BY_ONE = 60;
/** The most devices of one kind that a large site's tile draws one by one. */
export const KIND_SQUARES = 8;
/** Tiles drawn at first, and how many more each press adds. */
export const TILES = 12;

/** How large a site is. */
export type SiteSize = 'many' | 'dozens' | 'few';

/** The words of each size, the largest first. */
export const SIZE_WORDS: Record<SiteSize, string> = {
	many: `More than ${DRAWN_ONE_BY_ONE} devices`,
	dozens: `${DOZENS_FROM} to ${DRAWN_ONE_BY_ONE}`,
	few: `Fewer than ${DOZENS_FROM}`
};

/** The state that a square shows. */
export type Mark = Pick<StateCount, 'label' | 'color' | 'icon'>;

/** One device as a square. */
export interface DeviceSquare {
	id: string;
	name: string;
	state: Mark;
	/** Drawn large: the device is in trouble. */
	trouble: boolean;
}

/** What a square needs of a device, from whichever answer names it. */
export type Named = Pick<TroubleRow, 'device_id' | 'name' | 'status'>;

/** The sites in trouble, the worst first, and the others by their size. */
export interface Board {
	hurt: SiteSummary[];
	calm: [SiteSize, SiteSummary[]][];
}

/**
 * How large a site is.
 *
 * @param devices - Its devices.
 * @returns Its size.
 */
export function sizeOf(devices: number): SiteSize {
	if (devices > DRAWN_ONE_BY_ONE) return 'many';
	return devices >= DOZENS_FROM ? 'dozens' : 'few';
}

/**
 * How many of some devices are Down: the one red state (12.8).
 *
 * @param states - Their counts by state.
 * @returns The count.
 */
export const downOf = (states: readonly StateCount[]): number =>
	states.reduce((n, s) => (s.color === 'red' ? n + s.count : n), 0);

/**
 * Say how many devices of a site are in trouble, and apart from them how many nobody can judge: a
 * collector in trouble says nothing of the devices (invariant 2).
 *
 * @param states - The devices by state.
 * @returns Such as `2 of 6 in trouble, 1 unknown`; null when no device needs a look.
 */
export function attentionText(states: readonly StateCount[]): string | null {
	const all = states.reduce((n, s) => n + s.count, 0);
	const look = states.filter((s) => s.bucket === 'attention');
	const unknown = look.filter((s) => isUnknown(s.label)).reduce((n, s) => n + s.count, 0);
	const trouble = look.reduce((n, s) => n + s.count, 0) - unknown;
	if (trouble === 0) return unknown === 0 ? null : `${unknown} of ${all} unknown`;
	return `${trouble} of ${all} in trouble${unknown > 0 ? `, ${unknown} unknown` : ''}`;
}

/**
 * The same in the room of a tile.
 *
 * @param states - The devices by state.
 * @returns Such as `2 of 6, 1 unknown`, or how many devices there are when none needs a look.
 */
export function shortAttention(states: readonly StateCount[]): string {
	const all = states.reduce((n, s) => n + s.count, 0);
	return attentionText(states)?.replace(' in trouble', '') ?? `none of ${all}`;
}

/**
 * Say how many sites have trouble, and how many only have devices that nobody can judge.
 *
 * @param hurt - The sites with a tile.
 * @returns Such as `5 sites have trouble. 1 site has devices that are unknown.`
 */
export function hurtText(hurt: readonly SiteSummary[]): string {
	const known = hurt.filter((s) =>
		s.states.some((c) => c.bucket === 'attention' && !isUnknown(c.label))
	).length;
	const sites = (n: number) => `${n} ${n === 1 ? 'site has' : 'sites have'}`;
	const dark = hurt.length - known;
	const first = known === 0 ? 'No site has trouble.' : `${sites(known)} trouble.`;
	return dark === 0 ? first : `${first} ${sites(dark)} devices that are unknown.`;
}

/**
 * Cut the sites into tiles and rows of squares.
 *
 * @param sites - The answer's sites.
 * @param each - Give every site a tile, also one with no trouble: for a few chosen sites (E.63 #31).
 * @returns The board. The site with the most devices Down comes first, then the most in trouble.
 */
export function siteBoard(sites: readonly SiteSummary[], each = false): Board {
	const hurt = sites
		.filter((s) => each || s.trouble_total > 0)
		.sort((a, b) => downOf(b.states) - downOf(a.states) || b.trouble_total - a.trouble_total);
	const calm = sites.filter((s) => !each && s.trouble_total === 0);
	const rows = (Object.keys(SIZE_WORDS) as SiteSize[]).map((size): [SiteSize, SiteSummary[]] => [
		size,
		calm.filter((s) => sizeOf(s.devices) === size)
	]);
	return { hurt, calm: rows.filter(([, list]) => list.length > 0) };
}

/**
 * Put new values into a board whose order is held: no tile and no square moves.
 *
 * @param held - The board as it stood.
 * @param sites - The sites of the newest answer.
 * @returns The same places with the new values; a site that is gone is left out.
 */
export function renewedBoard(held: Board, sites: readonly SiteSummary[]): Board {
	const now = new Map(sites.map((s) => [s.site_id, s]));
	const fresh = (some: readonly SiteSummary[]) => some.flatMap((s) => now.get(s.site_id) ?? []);
	return {
		hurt: fresh(held.hurt),
		calm: held.calm.map(([size, list]) => [size, fresh(list)])
	};
}

/**
 * Tell whether two boards have the same sites in the same places.
 *
 * @param a - A board.
 * @param b - Another one.
 * @returns True when nothing would move.
 */
export function sameBoard(a: Board, b: Board): boolean {
	const text = ({ hurt, calm }: Board) =>
		[hurt, ...calm.map(([, list]) => list)].map((s) => s.map((x) => x.site_id).join()).join(';');
	return text(a) === text(b);
}

/**
 * Put new values into squares or lines whose order is held. What is new stands last.
 *
 * @param held - The things as they stood.
 * @param fresh - The things of the newest answer.
 * @param keyOf - Tells one from another.
 * @returns The things to show; one that is gone is left out.
 */
export function inPlace<T>(
	held: readonly T[],
	fresh: readonly T[],
	keyOf: (one: T) => string
): T[] {
	const now = new Map(fresh.map((one) => [keyOf(one), one]));
	const had = new Set(held.map(keyOf));
	return [
		...held.flatMap((one) => now.get(keyOf(one)) ?? []),
		...fresh.filter((one) => !had.has(keyOf(one)))
	];
}

/**
 * What a site shows on its one square.
 *
 * @param site - The site.
 * @returns Its trouble, if any; else OK, or that nobody polls a device there: that is no trouble, and not OK either.
 */
export function calmMark(site: SiteSummary): Mark {
	// The order of the board may be held while trouble comes: the square shows it where it stands.
	const shown =
		site.states.find((s) => s.bucket === 'attention') ??
		site.states.find((s) => s.color === 'green') ??
		site.states.find((s) => isMaintenance(s.label));
	if (shown) return shown;
	const label = site.devices === 0 ? 'no device' : 'no device is polled';
	return { label, color: 'gray', icon: '○' };
}

/**
 * Say how many devices a site has.
 *
 * @param n - The count.
 * @returns Such as `1 device`.
 */
export const devicesText = (n: number): string => `${n} ${n === 1 ? 'device' : 'devices'}`;

/**
 * The squares of a tile of up to 60 devices: those in trouble first.
 *
 * The names come from another read than the trouble, so the trouble of the newer one wins.
 *
 * @param site - The site at a glance.
 * @param rows - The site's devices from the device list; undefined until they are there.
 * @returns A square for each device that has a name so far.
 */
export function deviceSquares(
	site: SiteSummary,
	rows: readonly Named[] | undefined
): DeviceSquare[] {
	const square = (r: Named, trouble: boolean): DeviceSquare => {
		const { label, color, icon } = r.status;
		return { id: r.device_id, name: r.name, state: { label, color, icon }, trouble };
	};
	const named = new Set(site.trouble.map((r) => r.device_id));
	const others = (rows ?? []).filter((r) => !named.has(r.device_id));
	const bad = site.trouble_total > site.trouble.length;
	return [
		...site.trouble.map((r) => square(r, true)),
		...others
			.map((r) => square(r, bad && r.status.bucket === 'attention'))
			.sort((a, b) => Number(b.trouble) - Number(a.trouble))
	];
}

/** One line of a large site's tile: a kind of device in trouble. */
export interface KindLine {
	kind: KindCount;
	/** Its devices in trouble by name; null when there are too many, or not every one has a name. */
	squares: DeviceSquare[] | null;
	/** How many are in each state of trouble, the worst first. */
	states: StateCount[];
}

/**
 * The lines of a tile of more than 60 devices.
 *
 * @param site - The site at a glance.
 * @returns One line for each kind in trouble.
 */
export function kindLines(site: SiteSummary): KindLine[] {
	return site.kinds
		.filter((k) => k.trouble > 0)
		.map((kind) => {
			const named = site.trouble.filter((r) => r.kind === kind.kind);
			const whole = named.length === kind.trouble && kind.trouble <= KIND_SQUARES;
			const squares = deviceSquares({ ...site, trouble: named, trouble_total: kind.trouble }, []);
			return {
				kind,
				squares: whole ? squares : null,
				states: kind.states.filter((s) => s.bucket === 'attention')
			};
		});
}

/**
 * The parts of the bar of a large site: each state's share, wide enough to be seen.
 *
 * @param states - The site's devices by state, the worst first.
 * @returns Each state with its share of the bar.
 */
export function barParts(states: readonly StateCount[]): { state: StateCount; share: number }[] {
	const all = states.reduce((n, s) => n + s.count, 0);
	return states.map((state) => ({ state, share: Math.max(state.count, all * 0.02) }));
}

/**
 * A text that changes when the trouble at a site does, so that its names are read again then.
 *
 * @param site - The site at a glance.
 * @returns The key.
 */
export function troubleKey(site: SiteSummary): string {
	const states = site.states.map((s) => `${s.label} ${s.count}`);
	return [...states, ...site.trouble.map((r) => r.device_id)].join(',');
}
