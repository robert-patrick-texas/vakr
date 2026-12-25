/**
 * Unit tests of the number boxes of a device's interface tables: the range, an empty box, and one
 * change with only what differs (E.49 #12, #13).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { ORDER_RANGE, numbersSeen, orderChange, readNumber, unsavedNumbers } from './order.ts';

describe('E.49 #13: a typed number', () => {
	it('takes 0 to 1,000,000, and an empty box clears it', () => {
		expect(readNumber('0')).toBe(0);
		expect(readNumber(' 42 ')).toBe(42);
		expect(readNumber(String(ORDER_RANGE.max))).toBe(1_000_000);
		expect(readNumber('')).toBeNull();
	});
	it('refuses what is not a whole number in range', () => {
		for (const text of ['-1', '1000001', '2.5', '1e3', 'x', '٣']) {
			expect(readNumber(text)).toBeUndefined();
		}
	});
});

describe('E.49 #12: one change for the page', () => {
	it('sends only what differs from the stored numbers', () => {
		const typed = { a: '10', b: '', c: '7', d: '' };
		const stored = { a: null, b: 3, c: 7, d: null };
		expect(orderChange(typed, stored)).toEqual({ body: { a: 10, b: null }, invalid: [] });
	});
	it('names each box that is not valid', () => {
		expect(orderChange({ a: 'x', b: '5' }, { a: null, b: null })).toEqual({
			body: { b: 5 },
			invalid: ['a']
		});
	});
});

describe('E.59 #14: the numbers that the page showed', () => {
	const row = (interface_id: string, display_rank: number | null) =>
		({ ref: { interface_id }, display_rank }) as Parameters<typeof numbersSeen>[0][number];

	it('notes every row shown, and not only the ones typed in', () => {
		expect(numbersSeen([row('a', 1), row('b', null)])).toEqual({ a: 1, b: null });
	});

	it('keeps the first number of a row, whatever a refresh brings', () => {
		const first = numbersSeen([row('a', 1), row('b', null)]);
		expect(numbersSeen([row('a', 7), row('b', 2), row('c', 3)], first)).toEqual({
			a: 1,
			b: null,
			c: 3
		});
	});
});

describe('E.58 #18: how many numbers would be lost with the page', () => {
	it('counts what differs and what is not valid, and nothing that was typed back', () => {
		const seen = { a: null, b: 3, c: 7 };
		expect(unsavedNumbers({}, {})).toBe(0);
		expect(unsavedNumbers({ a: '10', b: '3', c: 'x' }, seen)).toBe(2);
		expect(unsavedNumbers({ a: '', c: '7' }, seen)).toBe(0);
	});
});
