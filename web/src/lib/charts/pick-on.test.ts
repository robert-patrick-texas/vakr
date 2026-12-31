/**
 * The pointer on a graph opens, moves and takes the box of a range (12.6, UI-010, UI-016; Appendix E.77).
 *
 * @packageDocumentation
 */
import { describe, expect, it, vi } from 'vitest';
import { RangePick, type Span } from '#lib/state/range-pick.svelte.ts';
import type { GraphRange } from '#lib/state/range.ts';
import { picksOn } from './pick-on.ts';
import { momentAt, stretchOf } from './plot-area.ts';

/** A window of 100 minutes on a plot of 1,000 pixels: 10 pixels are a minute. */
const WINDOW: Span = [6000, 12_000];

/** A stand-in for a plot: an event target with a place on the page. */
class Plot extends EventTarget {
	dataset: Record<string, string> = {};
	setPointerCapture = vi.fn();
	getBoundingClientRect = () => ({ left: 100, width: 1000 });
}

/**
 * Make a plot on which a range can be picked.
 *
 * @returns The plot's box, what was taken, a way to act on it, and the end of its listening.
 */
function plotted() {
	const plot = new Plot();
	const pick = new RangePick();
	const taken: GraphRange[] = [];
	pick.serve((range) => taken.push(range));
	const listening = new AbortController();
	const element = plot as unknown as HTMLElement;
	picksOn(element, listening.signal, pick, () => WINDOW);
	const act = (type: string, minute: number, more: object = {}) =>
		plot.dispatchEvent(
			Object.assign(new Event(type), {
				button: 0,
				ctrlKey: false,
				pointerId: 1,
				pointerType: 'mouse',
				clientX: 100 + minute * 10,
				...more
			})
		);
	return { plot, pick, taken, act, listening };
}
const minutes = (from: number, to: number) => ({
	preset: null,
	start: new Date((6000 + from * 60) * 1000).toISOString(),
	end: new Date((6000 + to * 60) * 1000).toISOString()
});

describe('E.77 #1: two clicks, or press, drag and let go', () => {
	it('opens at the first click, follows the pointer, and takes the range at the second', () => {
		const { pick, taken, act } = plotted();
		act('pointerdown', 20);
		act('pointerup', 20.3); // a hand is never quite still
		act('pointermove', 50);
		expect(pick.box).toEqual([6000 + 20 * 60, 6000 + 50 * 60]);
		expect(taken).toEqual([]);
		act('pointerdown', 60);
		expect(taken).toEqual([]);
		act('pointerup', 60);
		expect(taken).toEqual([minutes(20, 60)]);
		expect(pick.box).toBeNull();
	});

	it('takes the range when a drag ends, also outside the plot', () => {
		const { plot, taken, act } = plotted();
		act('pointerdown', 30);
		expect(plot.setPointerCapture).toHaveBeenCalledWith(1);
		act('pointermove', 10);
		act('pointerup', -40);
		expect(taken).toEqual([minutes(0, 30)]);
	});
});

describe('E.77 #4, #9: what is no pick', () => {
	it('E.77 #4: a drag that Escape ended takes nothing when the button is let go', () => {
		const { pick, taken, act } = plotted();
		act('pointerdown', 30);
		act('pointermove', 50);
		pick.cancel();
		act('pointermove', 60);
		act('pointerup', 60);
		expect([pick.box, pick.problem, taken]).toEqual([null, null, []]);
	});

	it('E.77 #9, UI-016: a finger, another button and Ctrl pick nothing', () => {
		const { plot, pick, taken, act } = plotted();
		for (const other of [
			{ pointerType: 'touch' },
			{ button: 2 },
			{ button: 1 },
			{ ctrlKey: true }
		]) {
			act('pointerdown', 20, other);
			act('pointerup', 60, other);
		}
		expect([pick.box, taken]).toEqual([null, []]);
		expect(plot.setPointerCapture).not.toHaveBeenCalled();
		act('pointerdown', 20, { pointerType: 'pen' });
		act('pointerup', 60, { pointerType: 'pen' });
		expect(taken).toEqual([minutes(20, 60)]);
	});

	it('a press that the browser took away was no click; an open box stays', () => {
		const { pick, act } = plotted();
		act('pointerdown', 20, { pointerType: 'pen' });
		act('pointercancel', 20, { pointerType: 'pen' });
		expect(pick.box).toBeNull();
		act('pointerdown', 20);
		act('pointerup', 20);
		act('pointerdown', 40, { pointerType: 'pen' });
		act('pointercancel', 40, { pointerType: 'pen' });
		expect(pick.box).toEqual([6000 + 20 * 60, 6000 + 20 * 60]);
	});

	it('listens no more once the graph is gone', () => {
		const { pick, act, listening } = plotted();
		listening.abort();
		act('pointerdown', 20);
		expect(pick.box).toBeNull();
	});
});

describe('E.77: where the box stands', () => {
	it('finds the moment under the pointer, and an end of the window past it', () => {
		const plot = new Plot() as unknown as Element;
		const at = (clientX: number) => momentAt({ clientX }, plot, WINDOW);
		expect([at(100), at(350), at(1100), at(0), at(5000)]).toEqual([
			6000, 7500, 12_000, 6000, 12_000
		]);
	});

	it('draws the part that the window holds, and a thin line for one moment', () => {
		expect(stretchOf([7500, 9000], WINDOW)).toEqual({ x: '25.000%', width: '25.000%' });
		expect(stretchOf([0, 9000], WINDOW)).toEqual({ x: '0.000%', width: '50.000%' });
		expect(stretchOf([7500, 7500], WINDOW)).toEqual({ x: '25.000%', width: '0.100%' });
		expect(stretchOf([0, 5000], WINDOW)).toBeNull();
		expect(stretchOf(null, WINDOW)).toBeNull();
	});
});
