/**
 * Whether a table stands in a section of half the page's width (UI-011; Appendix E.63 #5).
 *
 * About 620 px is too little for every column of a list. A table there leaves out what a wall leaves out,
 * and a little more, so that it never scrolls sideways. In the full width it has them all.
 *
 * @packageDocumentation
 */
import { getContext, setContext } from 'svelte';

const KEY = Symbol('vakr.half-width');

/**
 * Tell the tables inside the calling component how wide their section is.
 *
 * @param half - It has half the width.
 */
export function setHalfWidth(half: boolean): void {
	setContext(KEY, half);
}

/**
 * Tell whether the calling table has half the page's width.
 *
 * @returns False on every page without such sections.
 */
export function inHalfWidth(): boolean {
	return getContext<boolean | undefined>(KEY) === true;
}
