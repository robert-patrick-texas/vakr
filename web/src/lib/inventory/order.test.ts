/**
 * Unit tests of the number boxes of a device's interface tables: the range, an empty box, and one
 * change with only what differs (E.49 #12, #13).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { ORDER_RANGE, orderChange, readNumber } from './order.ts';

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
