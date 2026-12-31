/**
 * The delay of a group: a line for each device, which stops where nothing answered or nothing was
 * measured, and says which of the two it was (Appendix E.79; ICMP-009, MPOS-008, WEB-T09, invariants 1
 * and 2).
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { PositionLatency, Series, WindowView } from '#lib/api/types.ts';
import {
	delayAt,
	groupDelay,
	groupOptions,
	lineStyle,
	newestDelay,
	type GroupInput,
	type Member
} from './group-delay.ts';
import type { Palette } from './palette.ts';
import { epoch } from './series.ts';

vi.mock('./palette.ts', async (original) => ({
	...(await original<typeof import('./palette.ts')>()),
	themeColor: (name: string) => name
}));

const MS = { base: 'us', display: 'ms', divisor: 1000 };
const at = (minute: number, second = 0) =>
	new Date(Date.UTC(2026, 11, 31, 10, minute, second)).toISOString();
const window: WindowView = { start: at(0), end: at(10), preset: '1h', timezone: 'UTC' };
const words = { rtt: MS, now: at(10), zone: 'UTC', live: true };
const muted = { muted: 'grey', grid: 'grey' } as Palette;

/**
 * A series with one point a minute.
 *
 * @param values - The values; null is a point without one.
 * @param second - The second of each minute at which the device is polled.
 * @returns The series.
 */
function series(values: (number | null)[], second = 0): Series {
	const points = values.map((value, i) => ({ t: at(i, second), value, flags: [] }));
	return { metric: 'm', label: 'm', collector_id: 'e', position: 'east', points, gaps: 0,
		resolutions: [], markers: [], truncated: false, interval_seconds: 60 } as unknown as Series; // prettier-ignore
}

/**
 * A device whose polls were answered with a delay, lost, or not made.
 *
 * @param name - Its name.
 * @param polls - Microseconds; `x` for a poll that nobody answered, null for one that is missing.
 * @param second - The second at which it is polled.
 * @returns The device of a group.
 */
function device(name: string, polls: (number | 'x' | null)[], second = 0): Member {
	const position = {
		collector_id: 'e', position: 'east', smoke_mode: 'median_envelope', probes: [],
		median: series(polls.map((p) => (typeof p === 'number' ? p : null)), second),
		loss: series(polls.map((p) => (p === 'x' ? 100 : p === null ? null : 0)), second)
	} as unknown as PositionLatency; // prettier-ignore
	return { id: name, name, whole: `${name}.example.net`, position };
}

const TEN = Array.from({ length: 10 }, () => 1200);

describe('the delay of a group (E.79)', () => {
	it('gives each device its own line, and joins none', () => {
		const group = groupDelay([device('a', TEN), device('b', TEN.map(() => 48_000))], MS, window); // prettier-ignore
		expect(group.lines.map((l) => [l.id, l.delay[0]])).toEqual([
			['a', 1.2],
			['b', 48]
		]);
		expect(group.highest).toBe(48);
	});

	it('stops a line without an answer or a reading, never at 0, and says which it was', () => {
		const [line] = groupDelay([device('a', [1200, 'x', null, 1200])], MS, window).lines;
		if (!line) throw new Error('no line');
		expect(line.delay).toEqual([1.2, null, null, 1.2]);
		expect([0, 1, 2].map((i) => delayAt(line, i, 'ms'))).toEqual([
			'1.20 ms',
			'no answer',
			'not measured'
		]);
		line.loss[0] = 20;
		expect(delayAt(line, 0, 'ms')).toBe('1.20 ms, loss 20.0 %');
	});

	it('ends the line of a device whose readings stop, also at the times of the others', () => {
		const late = device('b', TEN, 30);
		const { xs, lines } = groupDelay([device('a', [1200, 1200]), late], MS, window);
		const stopped = lines[0];
		const last = xs.indexOf(epoch(at(8, 30)));
		expect(stopped?.delay[last]).toBeNull();
		expect(stopped && delayAt(stopped, last, 'ms')).toBe('not measured');
		// Between two of its polls nothing is missing: the line goes on.
		expect(stopped?.delay[xs.indexOf(epoch(at(0, 30)))]).toBeUndefined();
	});

	it('keeps the place of a device, and so its colour, while another has no reading', () => {
		const none = { ...device('a', []), position: undefined };
		const { lines } = groupDelay([none, device('b', [null, null]), device('c', TEN)], MS, window);
		expect(lines.map((l) => [l.id, l.place])).toEqual([['c', 2]]);
	});

	it('has eight styles: four colours, solid and then dashed', () => {
		const styles = Array.from({ length: 8 }, (_, k) => lineStyle(k, muted));
		expect(new Set(styles.map((s) => JSON.stringify(s))).size).toBe(8);
		expect(styles.map((s) => s.dash.length > 0)).toEqual([...Array(4).fill(false), ...Array(4).fill(true)]); // prettier-ignore
		expect(styles[4]?.stroke).toBe(styles[0]?.stroke);
	});
});

describe('the newest words of a device', () => {
	const newest = (polls: (number | 'x' | null)[], live = true) => {
		const [line] = groupDelay([device('a', polls)], MS, window).lines;
		return line && newestDelay(line, { ...words, live });
	};

	it('gives a value of now alone, and an old one with its time', () => {
		expect(newest(TEN)).toBe('1.20 ms');
		expect(newest([1200, 1200, null, null, null])).toBe('1.20 ms at 10:01');
	});

	it('says that a device gives no answer, and never its last delay in place of that', () => {
		const down = [1200, 1200, ...Array<'x'>(8).fill('x')];
		expect(newest(down)).toBe('no answer since 10:02');
		expect(newest(down, false)).toBe('no answer 10:02 to 10:10');
		expect(newest(TEN.map(() => 'x'))).toBe('no answer since 10:00');
	});
});

describe('the scale of a group', () => {
	let input: GroupInput;
	beforeEach(() => {
		const group = groupDelay([device('a', TEN)], MS, window);
		const span: [number, number] = [epoch(window.start), epoch(window.end)];
		input = { ...words, group, palette: muted, height: 170, span, right: 16, top: null };
	});
	const range = (made: GroupInput, highest: number | null) =>
		(groupOptions(made).scales?.['y']?.range as uPlot.Range.Function)(null as never, 0, highest as number, 'y'); // prettier-ignore

	it('begins at 0, and goes by its own lines or by the shared top', () => {
		expect(range(input, 10)).toEqual([0, 11]);
		expect(range({ ...input, top: 100 }, 10)[1]).toBeCloseTo(110);
		expect(range(input, null)).toEqual([0, 1]);
	});
});
