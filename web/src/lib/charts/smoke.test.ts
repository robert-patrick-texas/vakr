/**
 * The drawing "Smoke": the steps of a loss, the shades of the probes, and what a canvas is given to draw
 * (ICMP-009, WEB-T05, WEB-T09, MPOS-008; Appendix E.71).
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PositionLatency, Series, Unit } from '#lib/api/types.ts';
import { delayPart } from './latency.ts';
import { newestPoll, pollWords, spreadWords } from './latency-words.ts';
import type { Palette } from './palette.ts';
import { epoch, formatValue } from './series.ts';
import {
	NO_ANSWER,
	STEP_NAMES,
	lossStep,
	pointEdges,
	probePairs,
	smokeOf,
	stretches
} from './smoke.ts';
import { TICKS, smokeOptions, smokeRange, type SmokeInput } from './smoke-options.ts';

const MS: Unit = { base: 'us', display: 'ms', divisor: 1000 };
const at = (m: number) => `2026-12-26T10:${String(m).padStart(2, '0')}:00Z`;
const T = (m: number) => epoch(at(m));

/**
 * A series with a value for each minute.
 *
 * @param metric - Such as `loss_pct`.
 * @param values - The values; null is a gap.
 * @param edge - How far the lowest and the highest median are from each value.
 * @returns The series.
 */
function series(metric: string, values: (number | null)[], edge: number | null = null): Series {
	const points = values.map((value, m) => ({
		t: at(m), value, flags: [],
		low: value === null || edge === null ? null : value - edge,
		high: value === null || edge === null ? null : value + edge
	})); // prettier-ignore
	return { metric, label: metric, collector_id: 'c', position: 'east', gaps: 0, truncated: false,
		resolutions: [], markers: [], points, interval_seconds: 60 }; // prettier-ignore
}

/** One poll for each step of a loss, one that nobody answered, and one that is missing. */
const POLLS: (number | null)[][] = [
	[1100, 900, 1000, 1500, 1200],
	[1100, null, 1000, 1500, 1200],
	[null, null, 1000, 1500, 1200],
	[null, null, null, null, 1200],
	[null, null, null, null, null]
];
const position: PositionLatency = {
	collector_id: 'c', position: 'east', smoke_mode: 'probes', probes_truncated: false,
	probes: POLLS.map((rtts_us, m) => ({ t: at(m), rtts_us, median_us: null, loss_pct: 0, flags: [] })),
	median: series('rtt_median_us', [1100, 1200, 1200, 1200, null, null]),
	loss: series('loss_pct', [0, 20, 60, 80, 100, null]),
	jitter: series('jitter_us', []),
	polls: { measured: 5, with_loss: 4, unanswered: 1, counted_from: null, reason: null }
}; // prettier-ignore
const part = delayPart(position, MS);
const long = delayPart({ ...position, smoke_mode: 'median_envelope', probes: [],
	median: series('rtt_median_us', [1100, null, 1300], 200), loss: series('loss_pct', [0.4, null, 0]) }, MS); // prettier-ignore

describe('E.71: the steps of a loss', () => {
	it.each([
		[0, 0], [0.3, 1], [20, 1], [20.1, 2], [40, 2], [60, 2], [60.1, 3], [80, 3], [99.9, 3], [100, 4]
	])('a loss of %s is step %s', (loss, step) => expect(lossStep(loss)).toBe(step)); // prettier-ignore
	it.each([
		[20.025, 1, '20.0 %'], [20.049, 1, '20.0 %'], [20.06, 2, '20.1 %'], [60.025, 2, '60.0 %'], [60.05, 2, '60.0 %'], [60.06, 3, '60.1 %']
	])('a loss of %s is step %s, as its words "%s" say', (loss, step, words) => {
		expect([lossStep(loss), formatValue(loss, '%')]).toEqual([step, words]);
	}); // prettier-ignore
	it('never rounds a lost probe away, nor the only answer', () => {
		expect([0.001, 0.04, 99.96, 99.999].map(lossStep)).toEqual([1, 1, 3, 3]);
	});
	it('has no step where nothing was measured: neither "no loss" nor "no answer" (invariant 1)', () => {
		expect([lossStep(null), lossStep(undefined)]).toEqual([null, null]);
	});
	it('has a name and a tick of its own for each step, and each tick is taller', () => {
		expect(STEP_NAMES).toHaveLength(NO_ANSWER + 1);
		expect(TICKS).toHaveLength(NO_ANSWER + 1);
		expect(TICKS).toEqual([...new Set(TICKS)].toSorted((a, b) => a - b));
	});
});

describe('E.71: the smoke', () => {
	it('pairs the probes from the outside in, as SmokePing does', () => {
		expect(probePairs([1100, 900, 1000, 1500, 1200])).toEqual([[900, 1500], [1000, 1200]]); // prettier-ignore
		expect(probePairs([3, 1])).toEqual([[1, 3]]);
		expect(probePairs([5])).toEqual([]);
	});
	it('ends a shade on the median where a poll has too few answers, and never at 0', () => {
		const { shades, highest } = smokeOf(part.data, false, 60);
		expect(shades[0]).toEqual([[0.9, 1.5], [1, 1.5], [1, 1.5], [1.2, 1.2], null, null]); // prettier-ignore
		expect(shades[1]).toEqual([[1, 1.2], [1.1, 1.2], [1.2, 1.2], [1.2, 1.2], null, null]); // prettier-ignore
		expect(highest).toBe(1.5);
	});
	it('is the band of medians in a long window, in one shade', () => {
		const smoke = smokeOf(long.data, true, 60);
		expect(smoke.shades).toHaveLength(1);
		expect(smoke.shades[0]?.map((s) => s?.map((v) => v.toFixed(1)))).toEqual([['0.9', '1.3'], undefined, ['1.1', '1.5']]); // prettier-ignore
		expect(smoke.steps).toEqual([1, null, 0]);
		expect(stretches(smoke, (i) => smoke.median[i] != null)).toEqual([[0, 0], [2, 2]]); // prettier-ignore
	});
	it('draws no median whose loss is not known: it would read as "no loss" (invariant 1)', () => {
		const data = { ...part.data, loss: part.data.loss.with(0, null).with(1, undefined) };
		const { median, steps, shades } = smokeOf(data, false, 60);
		expect([median, steps].map((column) => column.slice(0, 3))).toEqual([[null, null, 1.2], [null, null, 2]]); // prettier-ignore
		expect(shades.map((shade) => shade.slice(0, 2))).toEqual([[null, null], [null, null]]); // prettier-ignore
	});
	it('leaves a time without a poll empty, however long it is', () => {
		const edges = pointEdges([0, 60, 121, 600], 60);
		expect(edges).toEqual([[-30, 30], [30, 90.5], [90.5, 151], [570, 630]]); // prettier-ignore
		const smoke = { ...smokeOf(part.data, false, 60), edges };
		expect(stretches(smoke, () => true)).toEqual([[0, 2], [3, 3]]); // prettier-ignore
	});
});

/** A rectangle that a hook drew, with its colour. */
type Drawn = [colour: string, x: number, y: number, width: number, height: number];

/**
 * Run the hooks of a graph on a canvas that keeps what it is given: one pixel for each second, and 100
 * pixels for each millisecond.
 *
 * @param input - The chart's inputs.
 * @returns The rectangles by colour, and how many paths were filled.
 */
function drawn(input: SmokeInput): { rects: Drawn[]; fills: number } {
	const rects: Drawn[] = [];
	let path: number[][] = [];
	let fills = 0;
	const nothing = () => undefined;
	const ctx = {
		fillStyle: '', beginPath: () => (path = []),
		rect: (...box: number[]) => path.push(box),
		fill: () => {
			fills += 1;
			for (const [x = 0, y = 0, w = 0, h = 0] of path) rects.push([ctx.fillStyle, x, y, w, h]);
		},
		...Object.fromEntries(['save', 'restore', 'clip', 'moveTo', 'lineTo', 'closePath', 'stroke', 'fillText'].map((name) => [name, nothing]))
	}; // prettier-ignore
	const u = {
		ctx, root: null, bbox: { left: 0, top: 0, width: 600, height: 200 },
		valToPos: (v: number, scale: string) => (scale === 'x' ? v - T(0) + 30 : 180 - v * 100)
	} as unknown as uPlot; // prettier-ignore
	const { drawClear = [], draw = [] } = smokeOptions(input).hooks ?? {};
	for (const hook of [...drawClear, ...draw]) hook?.(u);
	return { rects, fills };
}

describe('WEB-T09, invariant 1: what stands on the canvas', () => {
	const palette = { smoke: 'grey', muted: 'grey', words: 'black', loss: 'mark',
		lossSteps: ['none', 'few', 'many', 'most'] } as unknown as Palette; // prettier-ignore
	const input: SmokeInput = {
		part, smoke: smokeOf(part.data, false, 60), highest: 1.5, rtt: MS, zone: 'UTC', palette,
		height: 200, timesBelow: false, span: [T(0), T(10)], now: at(5)
	}; // prettier-ignore
	beforeEach(() => {
		vi.stubGlobal('devicePixelRatio', 1);
		vi.stubGlobal('getComputedStyle', () => ({ fontFamily: 'sans-serif' }));
	});
	afterEach(() => vi.unstubAllGlobals());

	it('has a stroke at each median in the colour of its loss, and a tick that grows with it', () => {
		expect(drawn(input).rects).toEqual([
			['none', 0, 68, 60, 3],
			['few', 60, 59, 60, 3], ['few', 88, 196, 4, 4],
			['many', 120, 59, 60, 3], ['many', 148, 193, 4, 7],
			['most', 180, 59, 60, 3], ['most', 208, 190, 4, 10],
			// Nobody answered: no stroke, and a mark as wide as the poll. The missing poll has nothing at all.
			['mark', 240, 186, 60, 14]
		]); // prettier-ignore
	});
	it('has no number and no line of the delay on the foot, and keeps those from 0 on', () => {
		const axis = smokeOptions(input).axes?.[1];
		const splits = [-0.5, 0, 0.5, 1];
		for (const filter of [axis?.filter, axis?.grid?.filter])
			expect(filter?.({} as uPlot, splits, 1, 24, 0.5)).toEqual([null, 0, 0.5, 1]);
	});
	it('takes one path for each shade and each colour, however many polls there are', () => {
		expect(drawn(input).fills).toBe(2 + 5);
	});
	it('keeps the zero of the delay above the foot, and one scale for two graphs (MPOS-008)', () => {
		for (const [height, timesBelow] of [
			[97, true],
			[119, false],
			[200, false]
		] as const) {
			const [low, top] = smokeRange({ ...input, height, timesBelow });
			const plot = height - (timesBelow ? 14 : 36);
			expect(top).toBeCloseTo(1.65);
			expect((-low / (top - low)) * plot).toBeGreaterThan(TICKS[NO_ANSWER] ?? 0);
		}
	});
});

describe('UI-010, 12.8: the words of a delay graph', () => {
	it('say each poll, one without an answer, and one that is missing', () => {
		expect(pollWords(part, 1, MS)).toBe(
			'median 1.20 ms, loss 20.0 %, probes 1.10 ms, 1.00 ms, 1.50 ms, 1.20 ms'
		);
		expect(pollWords(part, 4, MS)).toBe('median no reply, loss 100 %, probes none');
		expect(pollWords(part, 5, MS)).toBe('not measured');
		expect(pollWords(long, 0, MS)).toBe('median 1.10 ms, 0.900 to 1.30, loss 0.400 %');
	});
	it('say the spread beside a median, and none for one probe', () => {
		expect([0, 3, 4, null].map((i) => spreadWords(part, i))).toEqual([
			', 0.900 to 1.50',
			'',
			'',
			''
		]);
	});
	it('say the time of an old value (E.58 #19)', () => {
		expect(newestPoll(part, MS, at(4), 'UTC')).toBe('median no reply, loss 100 %, probes none');
		expect(newestPoll(part, MS, at(9), 'UTC')).toBe('median 1.20 ms at 10:03, loss 100 % at 10:04');
	});
});
