/**
 * The layer over a graph steps aside for the right-click menu, and comes back (UI-016).
 *
 * @packageDocumentation
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { openPictureMenu } from './picture-menu.ts';

/** A stand-in for uPlot's layer: an event target with a style. */
class Layer extends EventTarget {
	style = { pointerEvents: '' };
}

/**
 * Make a layer that steps aside.
 *
 * @returns The layer, and the controller that ends it.
 */
function layer() {
	const over = new Layer();
	const listening = new AbortController();
	openPictureMenu(over as unknown as HTMLElement, listening.signal);
	return { over, listening };
}

describe('UI-016: the right-click menu reaches the picture', () => {
	const page = new EventTarget();
	beforeEach(() => {
		vi.useFakeTimers();
		vi.stubGlobal('addEventListener', page.addEventListener.bind(page));
	});
	afterEach(() => {
		vi.useRealTimers();
		vi.unstubAllGlobals();
	});

	it('steps aside when the menu opens, until the pointer is back for a moment', () => {
		const { over } = layer();
		page.dispatchEvent(new Event('pointermove'));
		expect(over.style.pointerEvents).toBe('');
		over.dispatchEvent(new Event('contextmenu'));
		expect(over.style.pointerEvents).toBe('none');
		vi.advanceTimersByTime(60_000); // the menu may stay open for long
		expect(over.style.pointerEvents).toBe('none');
		page.dispatchEvent(new Event('pointermove'));
		vi.advanceTimersByTime(499);
		expect(over.style.pointerEvents).toBe('none');
		vi.advanceTimersByTime(1);
		expect(over.style.pointerEvents).toBe('');
	});

	it('listens no more once the chart is gone', () => {
		const { over, listening } = layer();
		listening.abort();
		over.dispatchEvent(new Event('contextmenu'));
		expect(over.style.pointerEvents).toBe('');
	});
});
