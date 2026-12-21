/**
 * A lazy graph is asked for once, the first time its card or row comes near the screen
 * (UI-016, DASH-001).
 *
 * @packageDocumentation
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { NEAR, whenVisible } from './reads-history.ts';

type Seen = (entries: { isIntersecting: boolean }[]) => void;

/** A stand-in for the browser's `IntersectionObserver`, which Node lacks. */
class Watcher {
	static last: Watcher | null = null;
	readonly seen: Seen;
	readonly margin: string | undefined;
	watched: unknown[] = [];
	stopped = 0;

	/**
	 * Remember what the code under test passed.
	 *
	 * @param seen - The callback.
	 * @param options - The options.
	 */
	constructor(seen: Seen, options?: IntersectionObserverInit) {
		this.seen = seen;
		this.margin = options?.rootMargin;
		Watcher.last = this;
	}

	/**
	 * Watch an element.
	 *
	 * @param element - The element.
	 */
	observe(element: unknown): void {
		this.watched.push(element);
	}

	/** Stop watching. */
	disconnect(): void {
		this.stopped += 1;
	}
}

afterEach(() => {
	vi.unstubAllGlobals();
	Watcher.last = null;
});

describe('UI-016, DASH-001: whenVisible', () => {
	it('calls once, when the element first comes near the screen, then stops watching', () => {
		vi.stubGlobal('IntersectionObserver', Watcher);
		const element = {} as Element;
		const then = vi.fn();
		whenVisible(element, then);
		const watcher = Watcher.last as unknown as Watcher;
		expect(watcher.watched).toEqual([element]);
		expect(watcher.margin).toBe(NEAR);
		watcher.seen([{ isIntersecting: false }]);
		expect(then).not.toHaveBeenCalled();
		watcher.seen([{ isIntersecting: true }]);
		expect(then).toHaveBeenCalledTimes(1);
		expect(watcher.stopped).toBe(1);
	});

	it('stops watching when its owner goes away first', () => {
		vi.stubGlobal('IntersectionObserver', Watcher);
		const stop = whenVisible({} as Element, () => undefined);
		stop();
		expect((Watcher.last as unknown as Watcher).stopped).toBe(1);
	});
});
