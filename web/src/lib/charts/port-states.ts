/**
 * The states of a port over time as one thin strip, with its words (UI-002, 12.5; Appendix E.80 #5).
 *
 * The timeline of an interface's own page has a row for each of admin and oper. A sum has up to
 * twelve interfaces, so here one strip has both: a port that a person shut is told from one that lost its
 * link. A stretch without samples is "no data", never "up" and never "down" (invariant 2).
 *
 * @packageDocumentation
 */
import type { StateSegment } from '#lib/api/types.ts';
import { clock, type PingState } from './ping.ts';
import { epoch } from './series.ts';

/** What a port was, over one stretch. */
export type PortState = 'up' | 'down' | 'shut' | 'other' | 'unknown';

/** The mark of each state: those of the ping strips, so a sign means one thing on every page. */
export const PORT_LOOK: Record<PortState, PingState> = {
	up: 'answered',
	down: 'none',
	shut: 'maintenance',
	other: 'some',
	unknown: 'unmeasured'
};

const WORDS: Record<PortState, string> = {
	up: 'up',
	down: 'down',
	shut: 'shut by a person',
	other: 'neither up nor down',
	unknown: 'no data'
};

/** One stretch, in Unix seconds. */
export interface PortStretch {
	state: PortState;
	start: number;
	end: number;
}

/**
 * The state of one segment of the timeline.
 *
 * @param segment - The segment.
 * @returns Its state.
 */
export function portState(segment: Pick<StateSegment, 'admin' | 'oper'>): PortState {
	const { admin, oper } = segment;
	if (admin === 'down') return 'shut';
	if (oper === null || oper === 'unknown') return 'unknown';
	if (oper === 'up') return 'up';
	return oper === 'down' || oper === 'lower-layer-down' ? 'down' : 'other';
}

/**
 * Turn a timeline into stretches of one state.
 *
 * @param segments - The API's segments, in time order.
 * @returns The stretches; two segments in a row with one state make one.
 */
export function portStretches(segments: readonly StateSegment[]): PortStretch[] {
	const found: PortStretch[] = [];
	for (const segment of segments) {
		const state = portState(segment);
		const last = found.at(-1);
		const [start, end] = [epoch(segment.start), epoch(segment.end)];
		if (last?.state === state && last.end >= start) last.end = end;
		else found.push({ state, start, end });
	}
	return found;
}

/** Stretches that the words name: the newest ones. */
const NAMED = 2;

/**
 * Say when a port was not up.
 *
 * @param stretches - Its stretches.
 * @param zone - The display zone.
 * @param end - The end of the window, in Unix seconds.
 * @param live - The window ends now, so the last stretch still lasts.
 * @returns Such as `down 20:20 to 21:10`, `down since 09:41`, or `up`.
 */
export function portWords(
	stretches: readonly PortStretch[],
	zone: string,
	end: number,
	live: boolean
): string {
	const other = stretches.filter((s) => s.state !== 'up');
	if (stretches.every((s) => s.state === 'unknown')) return WORDS.unknown;
	if (other.length === 0) return WORDS.up;
	const time = (at: number) => clock(at, zone, end);
	const named = other.slice(-NAMED).map((s) => {
		const lasts = live && s === stretches.at(-1);
		return `${WORDS[s.state]} ${lasts ? `since ${time(s.start)}` : `${time(s.start)} to ${time(s.end)}`}`;
	});
	const more = other.length - named.length;
	return `${named.join(', ')}${more > 0 ? `, and ${more} earlier` : ''}`;
}
