/**
 * What every section of a custom page shares: the window, the zone, the collectors and the device
 * (Appendix E.63 #7, #14).
 *
 * The page gives it once, as a function, so a section always reads the values of now.
 *
 * @example
 * ```ts
 * setFrame(() => ({ window, preset, zone, collectors, device, board, position })); // in the page
 * const page = frameOf(); // in a section, while it initialises
 * page().window;
 * ```
 *
 * @packageDocumentation
 */
import { getContext, setContext } from 'svelte';
import type { DelayCollector, DeviceRef, RangePreset } from '#lib/api/types.ts';
import type { GraphWindow } from './window.ts';

const KEY = Symbol('vakr.page-frame');

/** The values that the sections of one page share. */
export interface PageFrame {
	window: GraphWindow;
	/** The reader's preset; null for a custom range. */
	preset: RangePreset | null;
	zone: string;
	/** Every collector, and whether it gives data now. */
	collectors: DelayCollector[];
	/** The device that a page for any device is open for. */
	device: DeviceRef | null;
	/** The stored page; null for one that is not saved, which has no next page of a section. */
	board: { id: string; version: number } | null;
	/** The collector whose current values the tables show, but for the rows that name another one. */
	position: string;
	/** Why telemetry cannot be read now; null while it can. */
	unread: string | null;
	/** When the page's answer was worked out: what is read of now is read anew with it. */
	moment: string;
}

/**
 * Give the sections inside the calling component their shared values.
 *
 * @param read - Returns the values of now.
 */
export function setFrame(read: () => PageFrame): void {
	setContext(KEY, read);
}

/**
 * The shared values of the page around the calling component.
 *
 * @returns A function that returns the values of now.
 */
export function frameOf(): () => PageFrame {
	return getContext<() => PageFrame>(KEY);
}

/**
 * Tell whether the calling component stands on a custom page.
 *
 * @returns False on every other page.
 */
export function onCustomPage(): boolean {
	return getContext<unknown>(KEY) !== undefined;
}
