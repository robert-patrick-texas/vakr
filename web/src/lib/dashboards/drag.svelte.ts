/**
 * Drags a section of a custom page to another place with a pointer (UI-011; Appendix E.63 #11).
 *
 * The handle keeps the pointer until it is let go. The section under it shows where the dragged one would
 * go: before it or after it. Near an edge of the window the page scrolls. Escape, or a pointer that the
 * system takes away, leaves everything as it was.
 *
 * @packageDocumentation
 */

/** Distance from an edge of the window at which the page scrolls, and by how much, in pixels. */
const EDGE = 70;
const SCROLL = 18;

/** Where a dragged section would go. */
export interface Drop {
	/** The section that it would stand beside, by its place among the drawn ones. */
	at: number;
	side: 'before' | 'after';
}

/** One drag at a time. */
export class SectionDrag {
	/** The key of the section that is dragged. */
	lifted = $state<string | null>(null);
	drop = $state<Drop | null>(null);

	/**
	 * Start a drag. Call it on `pointerdown` of a section's handle.
	 *
	 * @param event - The press.
	 * @param key - The section.
	 * @param from - Its place among the drawn sections, from 0.
	 * @param done - Hears the new place when the pointer is let go over another section.
	 */
	start(
		event: PointerEvent & { currentTarget: HTMLElement },
		key: string,
		from: number,
		done: (to: number) => void
	): void {
		if (event.button !== 0) return;
		const handle = event.currentTarget;
		const ends = new AbortController();
		const { signal } = ends;
		const finish = (keep: boolean) => {
			const drop = this.drop;
			ends.abort();
			this.lifted = null;
			this.drop = null;
			if (!keep || !drop) return;
			const gap = drop.side === 'before' ? drop.at : drop.at + 1;
			// The section leaves a gap where it was, so the places after it move up by one.
			done(gap > from ? gap - 1 : gap);
		};
		handle.setPointerCapture(event.pointerId);
		this.lifted = key;
		handle.addEventListener('pointermove', (e) => this.#over(e as PointerEvent), { signal });
		handle.addEventListener('pointerup', () => finish(true), { signal });
		handle.addEventListener('pointercancel', () => finish(false), { signal });
		window.addEventListener(
			'keydown',
			(e) => {
				if (e.key !== 'Escape') return;
				e.stopPropagation();
				finish(false);
			},
			{ signal, capture: true }
		);
	}

	/**
	 * Find the section under the pointer.
	 *
	 * @param event - The move.
	 */
	#over(event: PointerEvent): void {
		const { clientX: x, clientY: y } = event;
		if (y < EDGE) window.scrollBy(0, -SCROLL);
		else if (y > window.innerHeight - EDGE) window.scrollBy(0, SCROLL);
		// Between two sections the last mark stays: what is marked is what happens.
		for (const section of document.querySelectorAll<HTMLElement>('[data-section]')) {
			const box = section.getBoundingClientRect();
			if (x < box.left || x > box.right || y < box.top || y > box.bottom) continue;
			// Halves stand beside each other: the left part of one means before it.
			const half = box.width < window.innerWidth * 0.6;
			const first = half ? x < box.left + box.width / 2 : y < box.top + box.height / 2;
			this.drop = { at: Number(section.dataset['section']), side: first ? 'before' : 'after' };
		}
	}
}
