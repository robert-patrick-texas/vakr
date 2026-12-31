/**
 * The states of a port over time as one thin strip, with its words (UI-002, 12.5; Appendix E.80 #5).
 *
 * The timeline of an interface's own page has a row for each of admin and oper. A sum has up to
 * twelve interfaces, so here one strip has both: a port that a person shut is told from one that lost its
 * link. A stretch without samples is "no data", never "up" and never "down" (invariant 2).
 *
 * The rule and the words are those of every list: `word_of` in `logic/link_state.py` (E.56).
 *
 * @packageDocumentation
 */
import type { StateSegment } from '#lib/api/types.ts';
import { clock, type PingState } from './ping.ts';
import { epoch } from './series.ts';

/** What a port was, over one stretch. */
export type PortState = 'up' | 'down' | 'shut' | 'unknown';

/** The mark of each state: those of the ping strips, so a sign means one thing on every page. */
export const PORT_LOOK: Record<PortState, PingState> = {
	up: 'answered',
	down: 'none',
	shut: 'maintenance',
	unknown: 'unmeasured'
};

/** The words of each state. */
export const PORT_WORDS: Record<PortState, string> = {
	up: 'up',
	down: 'down',
	shut: 'admin down',
	unknown: 'no data'
};

/** One stretch, in Unix seconds. */
export interface PortStretch {
	state: PortState;
	start: number;
	end: number;
}

/**
 * The state of one segment of the timeline, by the rule of `word_of` (E.56).
 *
 * @param segment - The segment.
 * @returns Its state: `unknown` when the pair proves nothing, and `shut` for a port under test too.
 */
export function portState(segment: Pick<StateSegment, 'admin' | 'oper'>): PortState {
	const { admin, oper } = segment;
	if (admin === null) return 'unknown';
	if (admin !== 'up') return 'shut';
	if (oper === null || oper === 'unknown') return 'unknown';
	return oper === 'up' ? 'up' : 'down';
}

/**
 * Turn a timeline into stretches of one state.
 *
 * @param segments - The API's segments, in time order.
 * @param cut - The API had more samples than one answer holds, and left out the newest ones. The silence at
 * the end is then no silence of the port.
 * @returns The stretches; two segments in a row with one state make one.
 */
export function portStretches(segments: readonly StateSegment[], cut = false): PortStretch[] {
	const found: PortStretch[] = [];
	for (const segment of segments) {
		const state = portState(segment);
		const last = found.at(-1);
		const [start, end] = [epoch(segment.start), epoch(segment.end)];
		if (last?.state === state && last.end >= start) last.end = end;
		else found.push({ state, start, end });
	}
	if (cut && found.at(-1)?.state === 'unknown') found.pop();
	return found;
}

/** Stretches that the words name: the newest ones. */
const NAMED = 2;

/** What the words of a strip need to know of its page and its answer. */
export interface StripTime {
	zone: string;
	/** The end of the window, in Unix seconds. */
	end: number;
	/** The window ends now, so the last stretch still lasts. */
	live: boolean;
	/** The window is longer than the 7 days that the API keeps. */
	long: boolean;
	/** The API left out the newest samples (`truncated`). */
	cut: boolean;
}

/**
 * Say when a port was not up.
 *
 * @param stretches - Its stretches.
 * @param page - The zone, the window, and what the answer lacks of it.
 * @returns Such as `down 20:20 to 21:10`, `down since 09:41`, or `last 7 days: up`. The 7 days are those
 * before the end of the window, so a window of the past says that they are its own.
 */
export function stateWords(stretches: readonly PortStretch[], page: StripTime): string {
	const time = (at: number) => clock(at, page.zone, page.end);
	const last = stretches.at(-1);
	const before = page.long ? `last 7 days${page.live ? '' : ' of the window'}: ` : '';
	const after = page.cut && last ? `, read to ${time(last.end)} only` : '';
	return `${before}${notUp(stretches, time, page.live && !page.cut)}${after}`;
}

/**
 * Name the stretches in which a port was not up.
 *
 * @param stretches - Its stretches.
 * @param time - Words a time.
 * @param live - The last stretch still lasts.
 * @returns The newest ones, and how many came before; `up` where there is none.
 */
function notUp(
	stretches: readonly PortStretch[],
	time: (at: number) => string,
	live: boolean
): string {
	const other = stretches.filter((s) => s.state !== 'up');
	if (stretches.every((s) => s.state === 'unknown')) return PORT_WORDS.unknown;
	if (other.length === 0) return PORT_WORDS.up;
	const named = other.slice(-NAMED).map((s) => {
		const lasts = live && s === stretches.at(-1);
		return `${PORT_WORDS[s.state]} ${lasts ? `since ${time(s.start)}` : `${time(s.start)} to ${time(s.end)}`}`;
	});
	const more = other.length - named.length;
	return `${named.join(', ')}${more > 0 ? `, and ${more} earlier` : ''}`;
}
