/**
 * A circuit's rates in words: which direction each one is, and a blank one (META-007, E.41 #12).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { circuitRates, circuitType, megabits } from './circuits.ts';

describe('META-007, E.41 #12: a circuit’s rates as the interface sees them', () => {
	it('names the direction of each rate when they differ', () => {
		expect(circuitRates(500, 50, null)).toBe('500 Mb/s down (in), 50 Mb/s up (out)');
		expect(circuitRates(1000, 40, 1000)).toBe('1,000 Mb/s down (in), 40 Mb/s up (out)');
	});

	it('gives a blank rate the port speed', () => {
		expect(circuitRates(null, 40, 1000)).toBe('1,000 Mb/s down (in), 40 Mb/s up (out)');
		expect(circuitRates(100, null, 1000)).toBe('100 Mb/s down (in), 1,000 Mb/s up (out)');
		expect(circuitRates(null, null, 1000)).toBe('1,000 Mb/s in both directions');
	});

	it('says that two equal rates count in both directions', () => {
		expect(circuitRates(200, 200, null)).toBe('200 Mb/s in both directions');
		expect(circuitRates(200, null, 200)).toBe('200 Mb/s in both directions');
	});

	it('keeps every digit that a person typed', () => {
		expect(circuitRates(155.52, 155.5, null)).toBe('155.52 Mb/s down (in), 155.5 Mb/s up (out)');
		expect(megabits(10_000_000)).toBe('10,000,000 Mb/s');
		expect(megabits(0.01)).toBe('0.01 Mb/s');
	});

	it('is a dash without a rate, never zero', () => {
		expect(circuitRates(null, null, null)).toBe('—');
		expect(circuitRates(100, null, null)).toBe('100 Mb/s down (in), — up (out)');
	});
});

describe('E.43 #27: a circuit’s type', () => {
	it('reads as words, and a type that only hirdir has as hirdir writes it', () => {
		expect(circuitType('point_to_point')).toBe('Point to point');
		expect(circuitType('Satellite')).toBe('Satellite');
		expect(circuitType('toString')).toBe('toString');
		expect(circuitType(null)).toBe('—');
	});
});
