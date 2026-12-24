/**
 * Whether the parts that open (`OpenPart`) start open (Appendix E.63 #1).
 *
 * On a standard page they start closed. A section of a custom page is there because somebody put it
 * there, so what it holds is in sight at once.
 *
 * @packageDocumentation
 */
import { getContext, setContext } from 'svelte';

const KEY = Symbol('vakr.open-parts');

/** Open every part inside the calling component from the start. */
export function openParts(): void {
	setContext(KEY, true);
}

/**
 * Tell whether a part starts open.
 *
 * @returns True inside a section of a custom page.
 */
export function partsOpen(): boolean {
	return getContext<boolean | undefined>(KEY) === true;
}
