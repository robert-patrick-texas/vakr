/**
 * What a reader can graph together from a list, and the address that holds the choice (Appendix E.81).
 *
 * The lists read this file and no other of the custom pages, so they stay as light as they were.
 *
 * @example
 * ```ts
 * togetherHref('combined', ['0190…', '0191…']); // '/interfaces/together?id=0190…&id=0191…'
 * ```
 *
 * @packageDocumentation
 */
import { query } from '#lib/links.ts';

/** For each kind of section that a list can fill: its page, what it takes, and how many. */
export const TOGETHER = {
	group_delay: { path: '/devices/together', list: '/devices', noun: 'devices', least: 1, most: 8 },
	combined: {
		path: '/interfaces/together',
		list: '/interfaces',
		noun: 'interfaces',
		least: 2,
		most: 12
	}
} as const;

/** A kind of section that a list can fill. */
export type Together = keyof typeof TOGETHER;

/**
 * Read the chosen IDs of an address.
 *
 * @param params - The address: `id`, once for each.
 * @returns The IDs in their order, each one once.
 */
export function chosenIn(params: Pick<URLSearchParams, 'getAll'>): string[] {
	return [...new Set(params.getAll('id'))].filter((id) => id !== '');
}

/**
 * Say how many a graph takes.
 *
 * @param kind - The kind of section.
 * @returns Such as `2 to 12 interfaces`.
 */
export function boundsOf(kind: Together): string {
	const { least, most, noun } = TOGETHER[kind];
	return `${least} to ${most} ${noun}`;
}

/**
 * Tell whether a graph takes as many.
 *
 * @param kind - The kind of section.
 * @param count - How many are chosen.
 * @returns False for too few and for too many.
 */
export function fits(kind: Together, count: number): boolean {
	return count >= TOGETHER[kind].least && count <= TOGETHER[kind].most;
}

/**
 * Link to the page that graphs some records together.
 *
 * @param kind - The kind of section.
 * @param ids - The chosen UUIDs.
 * @returns The path.
 */
export function togetherHref(kind: Together, ids: readonly string[]): string {
	return `${TOGETHER[kind].path}${query({ id: ids })}`;
}

/**
 * Read which section a new page starts with.
 *
 * @param params - The address of the new page: `with`, and the IDs.
 * @returns The kind and the IDs; null when the address names none.
 */
export function startsWith(
	params: Pick<URLSearchParams, 'get' | 'getAll'>
): { kind: Together; ids: string[] } | null {
	const kind = params.get('with');
	return kind === 'group_delay' || kind === 'combined' ? { kind, ids: chosenIn(params) } : null;
}
