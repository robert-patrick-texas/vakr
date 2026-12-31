/**
 * A range that is picked on a graph: its edges, both directions, a box that is too short, and a refresh in
 * the middle (12.6, UI-010; Appendix E.77).
 *
 * @packageDocumentation
 */
import { describe, expect, it, vi } from 'vitest';
import { RangePick, type Span } from './range-pick.svelte.ts';
import type { GraphRange } from './range.ts';

/** 2026-12-31 19:00:00 UTC, and a window of 6 hours around it that starts and ends inside a minute. */
const SEVEN = Date.UTC(2026, 11, 31, 19) / 1000;
const HOUR = 3600;
const WINDOW: Span = [SEVEN - 2 * HOUR + 20, SEVEN + 4 * HOUR + 20];
const iso = (at: number) => new Date(at * 1000).toISOString();
const custom = (from: number, to: number): GraphRange => ({
	preset: null,
	start: iso(from),
	end: iso(to)
});

/**
 * Make a box that a bar serves.
 *
 * @returns The box, and what the bar heard.
 */
function served() {
	const pick = new RangePick();
	const take = vi.fn<(range: GraphRange) => void>();
	const end = pick.serve(take);
	return { pick, take, end };
}

describe('E.77: a range picked on a graph', () => {
	it('E.77 #1, #5: goes from the first click to the second, on whole minutes', () => {
		const { pick, take } = served();
		pick.start(SEVEN + 1812, WINDOW); // 19:30:12
		expect(pick.box).toEqual([SEVEN + 1800, SEVEN + 1800]);
		pick.move(SEVEN + 2 * HOUR, WINDOW);
		expect(pick.box).toEqual([SEVEN + 1800, SEVEN + 2 * HOUR]);
		expect(take).not.toHaveBeenCalled();
		pick.finish(SEVEN + 3.5 * HOUR - 25, WINDOW); // 22:29:35
		expect(take).toHaveBeenCalledExactlyOnceWith(custom(SEVEN + 1800, SEVEN + 3.5 * HOUR));
		expect([pick.box, pick.problem]).toEqual([null, null]);
	});

	it('E.77 #3: gives the same range from right to left', () => {
		const { pick, take } = served();
		pick.start(SEVEN + 3 * HOUR, WINDOW);
		pick.move(SEVEN + HOUR, WINDOW);
		expect(pick.box).toEqual([SEVEN + HOUR, SEVEN + 3 * HOUR]);
		pick.finish(SEVEN, WINDOW);
		expect(take).toHaveBeenCalledExactlyOnceWith(custom(SEVEN, SEVEN + 3 * HOUR));
	});

	it('E.77 #5: a box of less than a minute changes nothing, and says why until the next one', () => {
		const { pick, take } = served();
		pick.start(SEVEN, WINDOW);
		pick.finish(SEVEN + 20, WINDOW);
		expect(take).not.toHaveBeenCalled();
		expect(pick.box).toBeNull();
		expect(pick.problem).toBe('Too short: a range is at least 1 minute.');
		pick.start(SEVEN, WINDOW);
		expect(pick.problem).toBeNull();
		pick.finish(SEVEN + 60, WINDOW);
		expect(take).toHaveBeenCalledExactlyOnceWith(custom(SEVEN, SEVEN + 60));
	});

	it('E.77 #5: no edge is past the window, also where the window ends inside a minute', () => {
		const { pick, take } = served();
		pick.start(WINDOW[0] - 999, WINDOW);
		pick.finish(WINDOW[1] + 999, WINDOW);
		expect(take).toHaveBeenCalledExactlyOnceWith(custom(SEVEN - 2 * HOUR + 60, SEVEN + 4 * HOUR));
	});
});

describe('E.77: what happens while the box is open', () => {
	it('E.77 #5: the clock of the browser does not count, because the server gave the window', () => {
		vi.useFakeTimers({ now: (SEVEN - 24 * HOUR) * 1000 });
		const { pick, take } = served();
		pick.start(SEVEN, WINDOW);
		pick.finish(SEVEN + HOUR, WINDOW);
		vi.useRealTimers();
		expect(take).toHaveBeenCalledOnce();
	});

	it('E.77 #4: Cancel closes the box, and a click after it opens another', () => {
		const { pick, take } = served();
		pick.start(SEVEN, WINDOW);
		pick.cancel();
		expect(pick.box).toBeNull();
		pick.move(SEVEN + HOUR, WINDOW);
		pick.finish(SEVEN + HOUR, WINDOW); // the button that was still held
		expect([pick.box, pick.problem]).toEqual([null, null]);
		expect(take).not.toHaveBeenCalled();
	});

	it('E.77 #10: a refresh in the middle leaves the first edge at its time', () => {
		const { pick, take } = served();
		const later: Span = [WINDOW[0] + 600, WINDOW[1] + 600];
		pick.start(WINDOW[0], WINDOW);
		const first = pick.box?.[0] ?? 0;
		pick.move(SEVEN, later);
		expect(pick.box).toEqual([first, SEVEN]);
		pick.finish(later[1], later);
		expect(take).toHaveBeenCalledExactlyOnceWith(custom(first, SEVEN + 4 * HOUR + 600));
	});

	it('E.28: a box that a refresh made longer than 400 days changes nothing', () => {
		const { pick, take } = served();
		const long: Span = [SEVEN - 400 * 24 * HOUR, SEVEN];
		pick.start(long[0], long);
		pick.finish(long[1] + 60, [long[0] + 60, long[1] + 60]);
		expect(take).not.toHaveBeenCalled();
		expect(pick.problem).toBe('A range is at most 400 days.');
	});
});

describe('E.77 #8: who takes the range', () => {
	it('E.77 #8: opens nothing where no bar takes the range, as on a wall display', () => {
		const pick = new RangePick();
		pick.start(SEVEN, WINDOW);
		expect(pick.box).toBeNull();
		const { pick: gone, end } = served();
		gone.start(SEVEN, WINDOW);
		end();
		expect(gone.box).toBeNull();
		gone.start(SEVEN, WINDOW);
		expect(gone.box).toBeNull();
	});

	it('keeps the bar that has taken over when the one before it goes', () => {
		const { pick, take, end } = served();
		const next = vi.fn<(range: GraphRange) => void>();
		pick.serve(next);
		end();
		pick.start(SEVEN, WINDOW);
		pick.finish(SEVEN + HOUR, WINDOW);
		expect(take).not.toHaveBeenCalled();
		expect(next).toHaveBeenCalledOnce();
	});
});
