/**
 * Which interface a sum lacks, when, and why, in words (Appendix E.78; RATE-004, UI-010, UI-015,
 * SNMP-006).
 *
 * vakr reads the counters of a port only while it is up. So a circuit that is down leaves no traffic, and never
 * a 0. The timeline of its state then has the reason: "ACME-7001 was down 20:20 to 21:10". Where the
 * timeline does not say so, the words are "not measured", and never a guess.
 *
 * @packageDocumentation
 */
import type { TimelineView } from '#lib/api/types.ts';
import { clock } from './ping.ts';
import { portState, PORT_WORDS } from './port-states.ts';
import { epoch } from './series.ts';
import type { Lack } from './sum-steps.ts';
import type { SummedSeries } from './sums.ts';

/** A stretch in Unix seconds. */
export type Stretch = [start: number, end: number];

/** A stretch in which an interface was not measured, with the state that explains it. */
export interface Reason {
	start: number;
	end: number;
	/** Such as `down`; null where the timeline has no reason. */
	state: string | null;
	/** Nothing says that it ended before the stretch did. */
	open: boolean;
}

/** Stretches of one interface that the words name: those with a reason first, and then the longest. */
const NAMED = 2;

/**
 * When each interface is missing from some sums.
 *
 * @param lacks - The stretches of all the sums.
 * @returns For each interface, its stretches in the order of time; those that touch are one.
 */
export function lackingOf(lacks: readonly Lack[]): Map<string, Stretch[]> {
	const found = new Map<string, Stretch[]>();
	for (const { ids, start, end } of [...lacks].sort((a, b) => a.start - b.start)) {
		for (const id of ids) {
			const own = found.get(id) ?? [];
			const last = own.at(-1);
			if (last && start <= last[1]) last[1] = Math.max(last[1], end);
			else own.push([start, end]);
			found.set(id, own);
		}
	}
	return found;
}

/**
 * How far a change of the state and a stretch of a sum may be apart and still be one event: a step of the
 * graph, and the two polls that the first rate after a change needs.
 *
 * @param s - The sum.
 * @returns Seconds.
 */
export function slackOf(s: SummedSeries): number {
	return (s.resolutions[0]?.bucket_seconds ?? 0) + 2 * (s.interval_seconds ?? 0);
}

/**
 * Word the state of a port that carries no traffic, by the rule and in the words of its strip (E.80 #5).
 *
 * @param segment - A segment of its timeline.
 * @returns Such as `down`; null for a port that is up, and where nobody knows its state.
 */
function stateOf(segment: TimelineView['segments'][0]): string | null {
	const state = portState(segment);
	return state === 'up' || state === 'unknown' ? null : PORT_WORDS[state];
}

/**
 * Find why an interface was not measured in a stretch.
 *
 * A stretch begins and ends with a step of the graph, which may be hours long. The timeline knows the minute, so
 * an edge of the state counts in place of one of the stretch where the two are one event.
 *
 * @param stretch - The stretch.
 * @param segments - The timeline of its state; empty when nobody could read it.
 * @param slack - Seconds that an edge of the two may be apart.
 * @returns The parts of the stretch, in the order of time.
 */
export function reasonsOf(
	stretch: Stretch,
	segments: TimelineView['segments'],
	slack: number
): Reason[] {
	const parts: Reason[] = [];
	const [from, to] = stretch;
	let at = from;
	for (const segment of segments) {
		const state = stateOf(segment);
		const [begun, ended] = [epoch(segment.start), epoch(segment.end)];
		if (state === null || ended <= from || begun >= to) continue;
		const open = ended >= to || segment === segments.at(-1);
		const start = at - begun > slack ? at : begun;
		const end = ended - to > slack || (open && ended < to) ? to : ended;
		if (start - at > slack) parts.push({ start: at, end: start, state: null, open: false });
		const last = parts.at(-1);
		if (last?.state === state && last.end === start) [last.end, last.open] = [end, open];
		else parts.push({ start, end, state, open });
		at = end;
	}
	if (parts.length === 0 || to - at > slack)
		parts.push({ start: at, end: to, state: null, open: true });
	return parts;
}

/** What the words of a stretch need to know of the page. */
export interface Clock {
	zone: string;
	/** The end of the window, in Unix seconds. */
	end: number;
	/** The window ends now, so what covers its newest step still lasts. */
	live: boolean;
	/** The start of the newest step of the sums, in Unix seconds. */
	newest: number;
	/** The interface has a reading in that step. So it is back, though a part of the step may be missing. */
	here: boolean;
}

/**
 * Tell whether an interface is back in the newest step of every sum that has it.
 *
 * @param sums - The sums.
 * @param id - The interface.
 * @returns False while one of them lacks it for the whole step.
 */
export function isHere(sums: readonly SummedSeries[], id: string): boolean {
	return sums.every(({ sum }) => sum.never.includes(id) || sum.here.includes(id));
}

/**
 * Say when an interface was missing, and why.
 *
 * @param name - The interface.
 * @param reasons - The parts of its stretches, in the order of time.
 * @param page - The zone and the window.
 * @returns Such as `ACME-7001 was down 20:20 to 21:10`, or `ACME-7001 not measured since 09:41`.
 */
export function lackWords(name: string, reasons: readonly Reason[], page: Clock): string {
	const time = (t: number) => clock(t, page.zone, page.end);
	const length = (r: Reason) => r.end - r.start;
	const known = (r: Reason) => Number(r.state !== null);
	// A stretch without a reason has the length of whole steps, so it may look longer than an outage.
	const named = [...reasons]
		.sort((a, b) => known(b) - known(a) || length(b) - length(a))
		.slice(0, NAMED);
	let before = '';
	const said = reasons
		.filter((r) => named.includes(r))
		.map((r) => {
			const back = r.state === null && page.here;
			const lasts = page.live && r.open && r.end > page.newest && !back;
			const when = lasts ? `since ${time(r.start)}` : `${time(r.start)} to ${time(r.end)}`;
			const what = r.state ? `${lasts ? '' : 'was '}${r.state} ` : 'not measured ';
			const again = what === before;
			before = what;
			return `${again ? '' : what}${when}`;
		});
	const more = reasons.length - named.length;
	return `${name} ${said.join(', ')}${more > 0 ? ` and ${more} more` : ''}`;
}
