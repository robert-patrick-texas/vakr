/**
 * What each poll's ping came to, as stretches of one state (ICMP-009, UI-010; Appendix E.58 #4).
 *
 * The loss series of a collector has one point for each poll, or for each bucket of polls in a
 * long window. Points that follow each other with the same state make one stretch:
 *
 * - `answered`: no probe was lost.
 * - `some`: some probes were lost.
 * - `none`: every probe was lost.
 * - `maintenance`: the record carries that mark, whatever it measured.
 * - `unmeasured`: nothing was stored. This is never "no answer" (invariant 2).
 *
 * In a long window a point stands for a step of many polls. "Some" then says only that probes were
 * lost in the step: one poll of it may have had no answer at all. So the words count such steps
 * and name their length, and never call them "some loss" (`stripWords`).
 *
 * @example
 * ```ts
 * pingStretches(position.loss, view.window); // [{ state: 'answered', start: …, end: … }]
 * ```
 *
 * @packageDocumentation
 */
import type { Point, Series, WindowView } from '#lib/api/types.ts';
import { formatInstant } from '#lib/format/time.ts';
import { timeSpan } from './plot-area.ts';
import { epoch } from './series.ts';

/** What a stretch of polls came to. */
export type PingState = 'answered' | 'some' | 'none' | 'maintenance' | 'unmeasured';

/** The words of each state, in the order of the key. */
export const PING_WORDS: Record<PingState, string> = {
	answered: 'answered',
	some: 'some loss',
	none: 'no answer',
	maintenance: 'maintenance',
	unmeasured: 'not measured'
};

/** One stretch, in Unix seconds. */
export interface Stretch {
	state: PingState;
	start: number;
	end: number;
}

/** One strip, as `StripBoard` draws it. */
export interface Strip {
	key: string;
	/** Stands at the left, in the room of the value axis. */
	name: string;
	/** The whole name, where `name` is cut. */
	whole?: string;
	stretches: readonly Stretch[];
	/** Its points are steps of many polls. */
	steps: boolean;
	/** Text alternative of the drawing. */
	says: string;
}

/** Seconds of one poll when the answer names no step (E.9). */
const POLL_S = 60;

/**
 * The state of one point of a loss series.
 *
 * @param point - The point.
 * @returns Its state.
 */
export function pingState(point: Pick<Point, 'value' | 'flags'>): PingState {
	if (point.flags.includes('maintenance')) return 'maintenance';
	if (point.value === null) return 'unmeasured';
	if (point.value <= 0) return 'answered';
	return point.value >= 100 ? 'none' : 'some';
}

/**
 * How long one point of a series stands for.
 *
 * @param series - The series.
 * @returns Seconds: the bucket, else the usual distance between two points.
 */
export function stepOf(series: Series): number {
	const bucket = series.resolutions.at(-1)?.bucket_seconds;
	if (bucket) return bucket;
	const times = series.points.map((p) => epoch(p.t));
	const steps = times
		.slice(1)
		.map((t, i) => t - (times[i] ?? t))
		.sort((a, b) => a - b);
	return steps[steps.length >> 1] || POLL_S;
}

/**
 * Turn a collector's loss series into stretches that cover the window.
 *
 * @param loss - The loss series.
 * @param window - The answer's window.
 * @returns Stretches in time order. A sliver shorter than one step at either edge is left out:
 * the window starts between two polls, and nothing is missing there.
 */
export function pingStretches(loss: Series, window: WindowView): Stretch[] {
	const [start, end] = timeSpan(window);
	const step = stepOf(loss);
	const found: Stretch[] = [];
	const add = (state: PingState, from: number, to: number) => {
		const last = found.at(-1);
		if (to <= from) return;
		if (last?.state === state && last.end >= from) last.end = to;
		else found.push({ state, start: from, end: to });
	};
	const points = loss.points.map((p) => ({ at: Math.max(epoch(p.t), start), point: p }));
	add('unmeasured', start, points[0]?.at ?? end);
	points.forEach(({ at, point }, i) => {
		const next = points[i + 1]?.at;
		// The newest point stands for one step, not for the rest of the window.
		add(pingState(point), at, next ?? Math.min(at + step, end));
		if (next === undefined) add('unmeasured', at + step, end);
	});
	const edge = (s: Stretch) => s.state === 'unmeasured' && s.end - s.start < step * 1.5;
	if (found.length > 1 && found[0] && edge(found[0])) found.shift();
	const last = found.at(-1);
	if (found.length > 1 && last && edge(last)) found.pop();
	return found;
}

/**
 * A short time for a stretch: the clock, with the date where it is another day than the end.
 *
 * @param at - Unix seconds.
 * @param zone - The display zone.
 * @param now - The end of the window.
 * @returns Such as `09:18`, or `12-23 21:40`.
 */
export function clock(at: number, zone: string, now: number): string {
	const text = formatInstant(new Date(at * 1000), zone);
	const today = formatInstant(new Date(now * 1000), zone).slice(0, 10);
	return text.startsWith(today) ? text.slice(11, 16) : text.slice(5, 16);
}

/**
 * Say what a strip of single polls shows.
 *
 * @param stretches - The strip's stretches.
 * @param zone - The display zone.
 * @param end - The end of the window, in Unix seconds.
 * @param most - How many stretches to name, the newest ones.
 * @param live - The window ends now, so a stretch that reaches its end still lasts.
 * @returns Such as `No answer 13:50 to 13:52.` or `Every poll answered.`
 */
export function pingWords(
	stretches: readonly Stretch[],
	zone: string,
	end: number,
	most: number,
	live = true
): string {
	const other = stretches.filter((s) => s.state !== 'answered');
	if (stretches.length === 0 || stretches.every((s) => s.state === 'unmeasured'))
		return 'Not measured in this window.';
	if (other.length === 0) return 'Every poll answered.';
	const lasting = live ? stretches.at(-1) : undefined;
	const named = other.slice(-most).map((s) => {
		const word = PING_WORDS[s.state];
		const from = clock(s.start, zone, end);
		const text = s === lasting ? `since ${from}` : `${from} to ${clock(s.end, zone, end)}`;
		return `${word.charAt(0).toUpperCase()}${word.slice(1)} ${text}`;
	});
	const more = other.length - named.length;
	return `${named.join('; ')}${more > 0 ? `; and ${more} earlier` : ''}.`;
}

/** The words of each state where a point is a step of many polls. */
export const STEP_WORDS: Record<PingState, string> = { ...PING_WORDS, some: 'lost probes' };

/**
 * Tell how long the steps of a series are.
 *
 * @param loss - The loss series.
 * @returns Such as `10 min`, or `up to 2 h` where they differ; null when each point is one poll.
 */
export function stepText(loss: Series): string | null {
	const lengths = new Set(loss.resolutions.map((r) => r.bucket_seconds ?? 0));
	const longest = Math.max(0, ...lengths);
	if (longest === 0) return null;
	const text = longest >= 3600 ? `${longest / 3600} h` : `${longest / 60} min`;
	return lengths.size > 1 ? `up to ${text}` : text;
}

/** What the words of a strip need to know. */
export interface StripInput {
	loss: Series;
	stretches: readonly Stretch[];
	zone: string;
	/** The end of the window, in Unix seconds. */
	end: number;
	/** The window ends now, so a stretch that reaches its end still lasts. */
	live: boolean;
	/** Since when the device is down, in Unix seconds, where the page says so already. */
	down?: number | null | undefined;
}

/**
 * Give an outage that still lasts one start time on a page. The state of the device knows the poll that found
 * it down, and a strip knows only the step of that poll, which begins up to one step before or after it.
 *
 * @param stretches - The strip's stretches.
 * @param down - Since when the device is down, in Unix seconds.
 * @param step - The length of a step, in seconds.
 * @returns The stretches for the words: "no answer" that lasts begins when the device went down.
 */
export function fromOutage(
	stretches: readonly Stretch[],
	down: number | null | undefined,
	step: number
): readonly Stretch[] {
	const last = stretches.at(-1);
	if (!down || last?.state !== 'none' || Math.abs(last.start - down) > 2 * step) return stretches;
	return [...stretches.slice(0, -1), { ...last, start: down }];
}

/** The order in which a strip tells of its steps, the worst first. */
const WORST_FIRST = ['none', 'some', 'unmeasured', 'maintenance'] as const;

/**
 * Say how many steps of each state a strip has, the worst first.
 *
 * @param input - The strip.
 * @param step - The length of a step, in words.
 * @param timed - Also give the time of the newest step of each state.
 * @returns One phrase for each state that occurs, besides "answered".
 */
function stepPhrases(input: StripInput, step: string, timed: boolean): string[] {
	const { loss, stretches, zone, end, live } = input;
	const within = (state: PingState, at: number) =>
		stretches.some((s) => s.state === state && at >= s.start && at < s.end);
	const start = stretches[0]?.start ?? 0;
	return WORST_FIRST.flatMap((state) => {
		const times = loss.points
			.filter((p) => pingState(p) === state)
			.filter((p) => within(state, Math.max(epoch(p.t), start)));
		const newest = stretches.findLast((s) => s.state === state);
		if (!newest) return [];
		// A step with some loss tells nothing of its end, so only the others can still last.
		if (live && state !== 'some' && newest === stretches.at(-1))
			return [`${STEP_WORDS[state]} since ${clock(newest.start, zone, end)}`];
		const n = Math.max(1, times.length);
		const when = `${clock(newest.start, zone, end)} to ${clock(newest.end, zone, end)}`;
		// These two last as long as they last: their time says more than a count of steps.
		if (state === 'unmeasured' || state === 'maintenance') return [`${STEP_WORDS[state]} ${when}`];
		const at = timed ? `, the newest ${when}` : '';
		return [`${STEP_WORDS[state]} in ${n} ${n === 1 ? 'step' : 'steps'} of ${step}${at}`];
	});
}

/**
 * Say what a strip shows, in the words that its points can carry.
 *
 * @param input - The strip.
 * @param room - `whole` is everything, for a screen reader; `line` is for the line above the strips;
 *   `first` is the worst state alone, for a line that several strips share.
 * @returns Such as `No answer 13:50 to 13:52.`, or `Lost probes in 3 steps of 10 min.`
 */
export function stripWords(input: StripInput, room: 'whole' | 'line' | 'first'): string {
	const whole = room === 'whole';
	const { loss, zone, end, live } = input;
	const stretches = live ? fromOutage(input.stretches, input.down, stepOf(loss)) : input.stretches;
	const step = stepText(loss);
	const plain = pingWords(stretches, zone, end, whole ? 5 : 1, live);
	if (step === null || !stretches.some((s) => s.state !== 'answered')) return plain;
	if (stretches.every((s) => s.state === 'unmeasured')) return plain;
	const [first = '', ...rest] = stepPhrases({ ...input, stretches }, step, whole);
	// The line has room for lost probes beside no answer, and says the length of a step once.
	const again = (phrase: string) =>
		first.endsWith(` of ${step}`) ? phrase.replace(` of ${step}`, '') : phrase;
	const lost = room === 'line' ? rest.filter((r) => r.startsWith(STEP_WORDS.some)) : [];
	const more = whole ? rest : lost.map(again);
	const text = [first, ...more].join('; ');
	return `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;
}
