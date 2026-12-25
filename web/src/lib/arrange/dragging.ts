/**
 * A row that is dragged by its handle: where it stands under the pointer, and the scroll at the edge of the
 * window (UI-005, UI-011; Appendix E.62 #15).
 *
 * The place comes from the height of the pointer alone: the row stands under it. So a quick drag lands where it
 * is let go: past the last row is the last place, and above the first row is the first. While a row is held near the upper or the
 * lower edge of the window the page scrolls, by a mouse and by a finger alike.
 *
 * @packageDocumentation
 */

/** A row on the screen. */
export interface RowBox {
	id: string;
	top: number;
	bottom: number;
}

/** This near to the edge of the window a held row scrolls the page. */
export const EDGE_PX = 56;
/** The most that the page scrolls in one frame. */
const FASTEST_PX = 16;
/** A press that moves less than this is no drag. */
const STILL_PX = 3;

/**
 * Find the place of a dragged row among the others.
 *
 * @param rows - The rows of its group on the screen, from the top, the dragged one among them.
 * @param ids - Every row of the group in order, the dragged one among them.
 * @param id - The dragged row.
 * @param y - The height of the pointer.
 * @returns Its place in the group, from 0.
 */
export function placeAt(
	rows: readonly RowBox[],
	ids: readonly string[],
	id: string,
	y: number
): number {
	const now = ids.indexOf(id);
	const before = rows.findIndex((r) => r.id === id);
	const own = rows[before];
	if (!own) return now;
	const height = own.bottom - own.top;
	// A row is passed where the dragged one, in its place, would be under the pointer. A higher row next to a
	// lower one never swings to and fro, for the way back is longer than the way there.
	const passed = rows.filter((r, i) =>
		i < before
			? y >= Math.min(r.bottom, r.top + height)
			: i > before && y >= Math.max(r.top, r.bottom - height)
	).length;
	if (passed === before) return now;
	const others = rows.filter((r) => r.id !== id);
	const rest = ids.filter((other) => other !== id);
	const above = others[passed - 1];
	return above ? rest.indexOf(above.id) + 1 : rest.indexOf(others[0]?.id ?? '');
}

/**
 * How far the page scrolls in the next frame.
 *
 * @param y - The height of the pointer.
 * @param height - The height of the window.
 * @returns Pixels, less than 0 for up; 0 away from the edges.
 */
export function scrollStep(y: number, height: number): number {
	const near = (left: number) =>
		Math.ceil(FASTEST_PX * Math.min(1, Math.max(0, (EDGE_PX - left) / EDGE_PX)));
	return near(height - y) || -near(y) || 0;
}

/** What a drag does. */
export interface Drag {
	/** The pointer is at this height, or the page moved under it. */
	over: (y: number) => void;
	/** The page can't scroll further down. */
	atEnd: () => void;
	/** The row is let go, or put back. */
	end: (save: boolean) => void;
}

/**
 * Follow the pointer until the row is let go.
 *
 * @param event - The press on the handle.
 * @param drag - What to do.
 */
export function follow(event: PointerEvent, drag: Drag): void {
	const watch = new AbortController();
	const { signal } = watch;
	let y = event.clientY;
	let frame = 0;
	let moving = false;
	const scroll = () => {
		const step = scrollStep(y, innerHeight);
		if (step === 0) return void (frame = 0);
		const from = scrollY;
		scrollBy(0, step);
		if (step > 0 && scrollY === from) drag.atEnd();
		drag.over(y);
		frame = requestAnimationFrame(scroll);
	};
	const move = (e: PointerEvent) => {
		if (e.pointerId !== event.pointerId) return;
		moving ||= Math.abs(e.clientY - event.clientY) > STILL_PX;
		if (!moving) return;
		y = e.clientY;
		drag.over(y);
		if (frame === 0) scroll();
	};
	const end = (save: boolean) => {
		watch.abort();
		cancelAnimationFrame(frame);
		drag.end(save);
	};
	// On the window: the handle's own row moves while it is dragged.
	addEventListener('pointermove', move, { signal });
	const up = (e: PointerEvent) => {
		if (e.pointerId !== event.pointerId) return;
		move(e); // a quick hand lets go where no move was told
		end(true);
	};
	addEventListener('pointerup', up, { signal });
	addEventListener('pointercancel', () => end(false), { signal });
	addEventListener('keydown', (e) => e.key === 'Escape' && end(false), { signal });
}
