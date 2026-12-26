/**
 * The words above the hits of a search (12.1, UI-011, E.73 #5).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import type { SearchHit } from '#lib/api/types.ts';
import { foundText } from './found.ts';

/**
 * Make some hits of one kind.
 *
 * @param n - How many.
 * @param kind - The kind.
 * @returns The hits.
 */
const hits = (n: number, kind: SearchHit['kind']) => Array.from({ length: n }, () => ({ kind }));

it('E.73 #5: each count has its noun, and a kind without a match is left out', () => {
	const totals: [string, number][] = [
		['device', 1],
		['interface', 0],
		['site', 2]
	];
	const found = [...hits(1, 'device'), ...hits(2, 'site')];
	expect(foundText({ hits: found, totals, truncated: false })).toBe('1 device, 2 sites.');
});

it('E.73 #5: a kind with more hits than the page shows says how many are shown', () => {
	const totals: [string, number][] = [
		['device', 3],
		['interface', 120]
	];
	const found = [...hits(3, 'device'), ...hits(50, 'interface')];
	expect(foundText({ hits: found, totals, truncated: true })).toBe(
		'3 devices, 120 interfaces (the first 50 are shown).'
	);
});

it('E.73 #5: an inventory that the search did not read whole is no kind with more hits', () => {
	const text = foundText({ hits: hits(1, 'tag'), totals: [['tag', 1]], truncated: true });
	expect(text).toBe('1 tag. vakr holds more records than a search reads, so some may be missing.');
});
