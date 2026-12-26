/**
 * The marks of a use near its capacity, and a value parted from its note (RATE-008, E.59 #1, #3).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { parted } from './readings.ts';
import { bitRate, percent, threeDigits, useLevel, usePercent } from './units.ts';

describe('E.59 #3: how near a use is to the capacity', () => {
	it('starts at 80% and at 95%, as the text rounds them', () => {
		for (const [pct, level] of [
			[0, null],
			[79.9, null],
			[79.96, 'high'],
			[80, 'high'],
			[94.9, 'high'],
			[94.96, 'full'],
			[100, 'full'],
			[150.7, 'over']
		] as const) {
			expect([pct, useLevel(pct)]).toEqual([pct, level]);
		}
	});

	it('gives a use that is not known no level', () => {
		for (const pct of [null, undefined, '96', Number.NaN]) expect(useLevel(pct)).toBeNull();
	});
});

describe('E.54 #5: a rate has three digits once it is rounded, as in the API', () => {
	it('goes to the next form at the number that a reader sees', () => {
		expect([1.25, 9.996, 12.5, 99.97, 125].map(threeDigits)).toEqual([
			'1.25',
			'10.0',
			'12.5',
			'100',
			'125'
		]);
		expect([999.4e6, 999.97e6].map(bitRate)).toEqual(['999 Mb/s', '1.00 Gb/s']);
	});
});

describe('E.73 #1: a share above 0 never reads as 0', () => {
	it('says "under 0.1%" below a tenth, in the words of the API', () => {
		for (const write of [percent, usePercent]) {
			expect([0.00097, 0.04, 0.0999].map((n) => write(n))).toEqual(Array(3).fill('under\xa00.1%'));
			expect([null, undefined, Number.NaN].map((n) => write(n))).toEqual(['—', '—', '—']);
		}
		expect([0, 0.1, 5.25, 42.123].map((n) => percent(n))).toEqual([
			'0.00%',
			'0.10%',
			'5.25%',
			'42.1%'
		]);
		expect([0, 0.1, 5.31, 100.4].map(usePercent)).toEqual(['0.0%', '0.1%', '5.3%', '100.4%']);
	});
});

describe('E.59 #1: a value and its note', () => {
	it('parts the brackets from the number and its unit', () => {
		expect(parted('500 Mb/s (circuit rate)')).toEqual(['500 Mb/s', '(circuit rate)']);
		expect(parted('1200.0% (over port speed) (stale)')).toEqual([
			'1200.0%',
			'(over port speed) (stale)'
		]);
		expect(parted('—')).toEqual(['—', null]);
	});
});
