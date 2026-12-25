/**
 * The numbers that a move changes (E.62 #15 to #17).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { moved, numbersFor, seenFor, type Placeable } from './moves.ts';

const row = (id: string, number: number | null = null, band = 'others'): Placeable => ({
	id,
	name: id,
	band,
	number
});

/**
 * Move a row and say which numbers change, and in which order the rows then stand.
 *
 * @param rows - The rows of one band.
 * @param id - The row.
 * @param place - Its new place.
 * @returns The change, and the order that the numbers give.
 */
function after(rows: Placeable[], id: string, place: number) {
	const change = numbersFor(moved(rows, id, place), id);
	const next = rows.map((r) => ({
		...r,
		number: r.id in change ? (change[r.id] ?? null) : r.number
	}));
	next.sort((a, b) => (a.number ?? 1e9) - (b.number ?? 1e9) || a.name.localeCompare(b.name, 'en'));
	return { change, order: next.map((r) => r.id).join('') };
}

describe('numbersFor (E.62 #16)', () => {
	it('numbers only the rows down to the moved one where nobody has a number', () => {
		const rows = ['a', 'b', 'c', 'd'].map((id) => row(id));
		expect(after(rows, 'd', 0)).toEqual({ change: { d: 10 }, order: 'dabc' });
		expect(after(rows, 'd', 2)).toEqual({ change: { a: 10, b: 20, d: 30 }, order: 'abdc' });
		expect(after(rows, 'a', 1)).toEqual({ change: { b: 10 }, order: 'bacd' });
	});

	it('takes a number between two neighbors where there is one', () => {
		const rows = [row('a', 10), row('b', 20), row('c', 30), row('d')];
		expect(after(rows, 'c', 1)).toEqual({ change: { c: 15 }, order: 'acbd' });
		expect(after(rows, 'c', 0)).toEqual({ change: { c: 4 }, order: 'cabd' });
		expect(after(rows, 'd', 1)).toEqual({ change: { d: 15 }, order: 'adbc' });
	});

	it('numbers anew from the first place on where there is no room', () => {
		const rows = [row('a', 1), row('b', 2), row('c', 3), row('d')];
		expect(after(rows, 'c', 1)).toEqual({ change: { a: 10, c: 20, b: 30 }, order: 'acbd' });
	});

	it('clears a number that the row no longer needs, and changes nothing for a row in its place', () => {
		const rows = [row('b', 10), row('a'), row('c')];
		expect(after(rows, 'b', 1)).toEqual({ change: { b: null }, order: 'abc' });
		expect(numbersFor(rows, 'b')).toEqual({});
		expect(numbersFor(rows, 'nobody')).toEqual({});
	});

	it('gives every order of six rows, whatever their numbers were', () => {
		for (const numbers of [[], [5, 5, 5], [0, 1, 2, 3, 4, 5], [10, 20, 20, 1_000_000]]) {
			const rows = ['a', 'b', 'c', 'd', 'e', 'f'].map((id, i) => row(id, numbers[i] ?? null));
			for (const { id } of rows) {
				for (let place = 0; place < rows.length; place++) {
					const want = moved(rows, id, place)
						.map((r) => r.id)
						.join('');
					expect(after(rows, id, place).order, `${id} to ${place}`).toBe(want);
				}
			}
		}
	});
});

describe('moved (E.62 #15)', () => {
	it('keeps a row inside its band', () => {
		const rows = [row('k', null, 'key'), row('l', null, 'key'), row('a'), row('b')];
		const ids = (id: string, place: number) =>
			moved(rows, id, place)
				.map((r) => r.id)
				.join('');
		expect(ids('b', 0)).toBe('klba');
		expect(ids('b', -5)).toBe('klba');
		expect(ids('k', 9)).toBe('lkab');
		expect(ids('gone', 0)).toBe('klab');
		expect(moved([row('k', null, 'key'), row('a')], 'k', 1).map((r) => r.id)).toEqual(['k', 'a']);
	});
});

describe('seenFor (E.56 #18, E.60 #21)', () => {
	it('names the rows that change, then those with a number, up to the bound', () => {
		const rows = [row('a'), row('b', 10), row('c'), row('d')];
		expect(seenFor(rows, { d: 5 }, 4)).toEqual({ a: null, b: 10, c: null, d: null });
		expect(Object.keys(seenFor(rows, { d: 5 }, 2))).toEqual(['d', 'b']);
	});
});
