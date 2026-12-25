/**
 * The devices in trouble as the lines of a list: by name, or one line for many of one site with the
 * same fault (UI-008, UI-014; Appendix E.62 #2).
 *
 * The sites at a glance name at most 12 devices in trouble for each site, with the whole count of
 * each state. So one site with 171 switches down never pushes another site out of the list, and a
 * line says how many it stands for. Devices that are Unknown for one reason, such as a collector in
 * trouble, are one line over all sites, and stand last: that says nothing of the devices.
 *
 * @example
 * ```ts
 * troubleLines(answer.sites); // [{ kind: 'device', … }, { kind: 'site', count: 8, … }]
 * ```
 *
 * @packageDocumentation
 */
import type { SiteSummary, StateCount, TroubleRow } from '#lib/api/types.ts';
import { some } from '#lib/format/counts.ts';

/** Devices of one site with the same fault that make one line. */
export const MANY_AT_SITE = 3;

/** A device in trouble with the site that it is at. */
export interface Placed {
	row: TroubleRow;
	site: SiteSummary;
	/** The newest answer does not have it here: the order is held, and the row waits to go. */
	gone?: true;
}

/** What every line has. */
interface LineBase {
	key: string;
	/** The state's label, color and icon, in the API's words. */
	state: Pick<StateCount, 'label' | 'color' | 'icon'>;
	/** The devices that the line can name. */
	named: Placed[];
	/** Every device that the line stands for. */
	count: number;
}

/** One device; many of one site; many over all sites that nobody can judge; or the rest of a site. */
export type TroubleLine =
	| (LineBase & { kind: 'device'; row: TroubleRow; site: SiteSummary })
	| (LineBase & { kind: 'site' | 'rest'; site: SiteSummary })
	| (LineBase & { kind: 'unknown'; sites: number });

/**
 * Say where the devices of a line over all sites are.
 *
 * @param sites - At how many sites; 0 when none of them has one.
 * @returns Such as `at 3 sites`.
 */
export const atSites = (sites: number): string =>
	sites === 0 ? 'without a site' : `at ${some(sites, 'site')}`;

/**
 * Tell whether a state says that nobody knows how the device is.
 *
 * @param label - The API's label, such as `Unknown — collector unavailable`.
 * @returns True for every kind of Unknown.
 */
export const isUnknown = (label: string): boolean => /^(Ping: )?Unknown\b/.test(label);

/**
 * Tell whether a state says that somebody works on the device. vakr still polls it (E.2 row 2).
 *
 * @param label - The API's label, such as `Maintenance (collection continues)`.
 * @returns True for Maintenance.
 */
export const isMaintenance = (label: string): boolean => /^(Ping: )?Maintenance\b/.test(label);

/**
 * The state shared by devices, as a line shows it.
 *
 * @param of - A state count.
 * @returns Its label, color and icon.
 */
const stateOf = (of: StateCount) => ({ label: of.label, color: of.color, icon: of.icon });

/**
 * Group the Unknown devices of all sites by their reason, where there are many.
 *
 * @param sites - The sites.
 * @returns One line for each reason that three devices or more share.
 */
function unknownLines(sites: readonly SiteSummary[]): TroubleLine[] {
	const states = new Map<string, { state: StateCount; count: number; sites: number }>();
	for (const { site_id, states: counts } of sites)
		for (const s of counts) {
			if (s.bucket !== 'attention' || !isUnknown(s.label)) continue;
			const had = states.get(s.label) ?? { state: s, count: 0, sites: 0 };
			// The devices without a site are at none.
			const at = had.sites + (site_id === null ? 0 : 1);
			states.set(s.label, { ...had, count: had.count + s.count, sites: at });
		}
	return [...states.values()]
		.filter(({ count }) => count >= MANY_AT_SITE)
		.map(({ state, count, sites: at }) => ({
			kind: 'unknown',
			key: `unknown ${state.label}`,
			state: stateOf(state),
			named: sites.flatMap((site) =>
				site.trouble.filter((r) => r.status.label === state.label).map((row) => ({ row, site }))
			),
			count,
			sites: at
		}));
}

/**
 * The lines of one state at one site.
 *
 * @param site - The site.
 * @param state - The state, with its count there.
 * @returns One line for many devices; else one for each device, and one for those with no name here.
 */
function siteLines(site: SiteSummary, state: StateCount): TroubleLine[] {
	const rows = site.trouble.filter((r) => r.status.label === state.label);
	const named = rows.map((row) => ({ row, site }));
	const key = `${site.site_id ?? 'none'} ${state.label}`;
	const base = { state: stateOf(state), site };
	// The devices without a site are at no one place, so they share no cause.
	if (site.site_id !== null && state.count >= MANY_AT_SITE)
		return [{ ...base, kind: 'site', key, named, count: state.count }];
	const lines: TroubleLine[] = named.map((one) => ({
		...base,
		kind: 'device',
		key: one.row.device_id,
		row: one.row,
		named: [one],
		count: 1
	}));
	const rest = state.count - rows.length;
	if (rest > 0) lines.push({ ...base, kind: 'rest', key: `${key} rest`, named: [], count: rest });
	return lines;
}

/**
 * Turn the sites at a glance into the lines of the list, the worst first.
 *
 * @param sites - The answer's sites, by region and name.
 * @returns The lines: by the severity of the state, then the larger number, then the site.
 */
export function troubleLines(sites: readonly SiteSummary[]): TroubleLine[] {
	const severity = new Map<string, number>();
	for (const { status } of sites.flatMap((s) => s.trouble))
		severity.set(status.label, status.severity);
	const rank = (line: TroubleLine) =>
		severity.get(line.state.label) ?? (line.state.color === 'red' ? 0 : 1000);
	const unknown = unknownLines(sites);
	const joined = new Set(unknown.map((line) => line.state.label));
	const lines = sites.flatMap((site) =>
		site.states
			.filter((s) => s.bucket === 'attention' && !joined.has(s.label))
			.flatMap((state) => siteLines(site, state))
	);
	// The sort is stable: devices of one state keep the order of the sites and of the device list.
	return [...lines.sort((a, b) => rank(a) - rank(b) || b.count - a.count), ...unknown];
}

/**
 * Since when the devices of a line are Down, where it is known: the first of them.
 *
 * @param line - The line.
 * @returns UTC ISO 8601 time; null when nobody knows it.
 */
export function lineSince(line: TroubleLine): string | null {
	const times = line.named.flatMap(({ row }) => row.status_since ?? []);
	return times.sort((a, b) => Date.parse(a) - Date.parse(b))[0] ?? null;
}

/** A line on the screen, which may stand for something that is not in the newest answer. */
export type ShownLine = TroubleLine & {
	/** The newest answer has no such line: the order is held, and the line waits to go. */
	gone?: true;
};

/**
 * Put new values into things whose order is held: none moves. What is new stands last, and what is over
 * stays, marked, until the order is let go.
 *
 * @param held - The things as they stood.
 * @param fresh - The things of the newest answer.
 * @param keyOf - Tells one from another.
 * @returns The things to show.
 */
function renewed<T extends object>(
	held: readonly T[],
	fresh: readonly T[],
	keyOf: (one: T) => string
): (T & { gone?: true })[] {
	const now = new Map(fresh.map((one) => [keyOf(one), one]));
	const had = new Set(held.map(keyOf));
	return [
		...held.map((one) => now.get(keyOf(one)) ?? { ...one, gone: true as const }),
		...fresh.filter((one) => !had.has(keyOf(one)))
	];
}

const deviceOf = (one: Placed) => one.row.device_id;

/**
 * Put new values into lines whose order is held, and into the devices of each line.
 *
 * @param held - The lines as they stood.
 * @param fresh - The lines of the newest answer.
 * @returns The lines to show.
 */
export function renewedLines(
	held: readonly ShownLine[],
	fresh: readonly TroubleLine[]
): ShownLine[] {
	const before = new Map(held.map((line) => [line.key, line.named]));
	return renewed<ShownLine>(held, fresh, (line) => line.key).map((line) => ({
		...line,
		named: line.gone
			? line.named
			: renewed(before.get(line.key) ?? line.named, line.named, deviceOf)
	}));
}

/**
 * Tell whether two lists show the same lines in the same places.
 *
 * @param a - A list.
 * @param b - Another one.
 * @param open - Whether a line shows its devices.
 * @returns True when nothing would move.
 */
export function sameLines(
	a: readonly ShownLine[],
	b: readonly ShownLine[],
	open: (line: ShownLine) => boolean
): boolean {
	const text = (lines: readonly ShownLine[]) =>
		lines
			.map((line) => [line.key, line.gone, ...(open(line) ? line.named.map(deviceOf) : [])].join())
			.join(';');
	return text(a) === text(b);
}
