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
}

/** Stretches of one interface that the words name: the longest ones. */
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
 * Word the state of a port that carries no traffic.
 *
 * @param oper - As the API has it, such as `lower-layer-down`.
 * @returns Such as `down`; null for a port that is up, and where nothing was read.
 */
function stateOf(oper: string | null): string | null {
	if (oper === null || oper === 'up') return null;
	return oper.endsWith('down') ? 'down' : oper.replaceAll('-', ' ');
}

/**
 * Find why an interface was not measured in a stretch.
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
	let [at] = stretch;
	const [, to] = stretch;
	for (const segment of segments) {
		const state = stateOf(segment.oper);
		const end = Math.min(to, epoch(segment.end));
		let start = Math.max(at, epoch(segment.start));
		if (state === null || end <= start) continue;
		if (start - at > slack) parts.push({ start: at, end: start, state: null });
		else start = at;
		const last = parts.at(-1);
		if (last?.state === state && last.end === start) last.end = end;
		else parts.push({ start, end, state });
		at = end;
	}
	const last = parts.at(-1);
	if (last && to - at <= slack) last.end = to;
	else parts.push({ start: at, end: to, state: null });
	return parts;
}

/** What the words of a stretch need to know of the page. */
export interface Clock {
	zone: string;
	/** The end of the window, in Unix seconds. */
	end: number;
	/** The window ends now, so what reaches its end still lasts. */
	live: boolean;
	slack: number;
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
	const longest = [...reasons].sort((a, b) => length(b) - length(a)).slice(0, NAMED);
	let before = '';
	const said = reasons
		.filter((r) => longest.includes(r))
		.map((r) => {
			const lasts = page.live && page.end - r.end <= page.slack;
			const when = lasts ? `since ${time(r.start)}` : `${time(r.start)} to ${time(r.end)}`;
			const what = r.state ? `${lasts ? '' : 'was '}${r.state} ` : 'not measured ';
			const again = what === before;
			before = what;
			return `${again ? '' : what}${when}`;
		});
	const more = reasons.length - longest.length;
	return `${name} ${said.join(', ')}${more > 0 ? ` and ${more} more` : ''}`;
}
