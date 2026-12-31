/**
 * The key of a graph as a row of switches, for the keyboard and a screen reader too (UI-011, 12.8,
 * WCAG 2.1.1; Appendix E.72).
 *
 * The chart library makes the key, and hides a line at a click on its entry. Here each such entry
 * becomes a button that says its name and whether its line shows. Enter and Space do what a click
 * does. The key is one stop of the Tab key, and the arrow keys go from entry to entry
 * (`a11y/roving.ts`), so a page of five graphs has five stops more, and not ten.
 *
 * An entry that has no line of its own is no button, and a click on it does nothing: the time, the
 * words "Average / peak", and the entries of a drawing whose series only say their values. On a wall
 * display no entry is one (`kiosk-context.ts`).
 *
 * @example
 * ```ts
 * const focused = focusedEntry(host); // before the chart is made anew
 * keyButtons(plot, 'Traffic', focused, signal);
 * ```
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import { roving } from '#lib/a11y/roving.ts';

/** Classes of the entries that switch nothing. */
const FIXED = ['u-quiet', 'u-spare', 'u-words', 'u-words-above', 'u-bare', 'u-dotless'];

/**
 * The entries of a chart's key, by the index of their series.
 *
 * @param u - The chart.
 * @returns The rows; none for a chart without a key.
 */
function entries(u: uPlot): HTMLElement[] {
	return [...u.root.querySelectorAll<HTMLElement>('.u-legend .u-series')];
}

/**
 * Name the entry that has the keyboard.
 *
 * @param host - The element that holds the chart.
 * @returns Its words; null when the focus is elsewhere.
 */
export function focusedEntry(host: HTMLElement): string | null {
	const at = document.activeElement;
	return at && host.contains(at) && at.matches('.u-legend th')
		? at.getAttribute('aria-label')
		: null;
}

/**
 * Tell a screen reader which lines show. Call it from a `setSeries` hook.
 *
 * @param u - The chart.
 */
export function sayShown(u: uPlot): void {
	entries(u).forEach((row, i) => {
		const button = row.querySelector('[role="button"]');
		button?.setAttribute('aria-pressed', String(u.series[i]?.show !== false));
	});
}

/**
 * Make the entries of a chart's key buttons.
 *
 * @param u - The chart, just made.
 * @param name - The graph's name.
 * @param focused - The entry that had the keyboard in the chart before this one, by its words.
 * @param plain - A wall display: the key has no control, and a click on it does nothing.
 * @param signal - Ends the listening when the chart is destroyed.
 */
export function keyButtons(
	u: uPlot,
	name: string,
	focused: string | null,
	plain: boolean,
	signal: AbortSignal
): void {
	const key = u.root.querySelector<HTMLElement>('.u-legend');
	if (!key) return;
	for (const part of key.querySelectorAll('tbody, tr, th, td'))
		part.setAttribute('role', 'presentation');
	key.setAttribute('role', 'group');
	key.setAttribute('aria-label', `Lines of ${name}`);
	entries(u).forEach((row, i) => {
		const entry = row.querySelector<HTMLElement>('th');
		if (i === 0 || plain || !entry || FIXED.some((c) => row.classList.contains(c))) return;
		entry.setAttribute('role', 'button');
		// Where a label is cut, the title of its row has the whole name.
		entry.setAttribute('aria-label', row.title || String(u.series[i]?.label ?? ''));
		entry.dataset['stop'] = '';
	});
	sayShown(u);
	// The library listens on each entry. This listens above it and first, so a click on what is no
	// button never gets there.
	const stop = (event: Event) => {
		if (!(event.target as Element).closest('[role="button"]')) event.stopPropagation();
	};
	key.addEventListener('click', stop, { capture: true, signal });
	const press = (event: KeyboardEvent) => {
		const entry = (event.target as Element).closest<HTMLElement>('[role="button"]');
		if (!entry || (event.key !== 'Enter' && event.key !== ' ')) return;
		event.preventDefault(); // the space bar would scroll the page
		if (!event.repeat) entry.click();
	};
	key.addEventListener('keydown', press, { signal });
	signal.addEventListener('abort', roving()(key));
	const again = [...key.querySelectorAll<HTMLElement>('[role="button"]')];
	again.find((entry) => entry.getAttribute('aria-label') === focused)?.focus();
}
