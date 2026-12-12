/**
 * A circuit's rates in words: which direction each one is, and one rate alone (META-007, E.41 #12).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { circuitRates } from './circuits.ts';

describe('META-007, E.41 #12: a circuit’s rates as the interface sees them', () => {
	it('names the direction of each rate when they differ', () => {
		expect(circuitRates(500, 50)).toBe('500 Mbit/s down (in), 50.0 Mbit/s up (out)');
	});

	it('says that one rate alone, or two equal ones, count in both directions', () => {
		expect(circuitRates(100, null)).toBe('100 Mbit/s in both directions');
		expect(circuitRates(null, 1.54)).toBe('1.54 Mbit/s in both directions');
		expect(circuitRates(200, 200)).toBe('200 Mbit/s in both directions');
	});

	it('is a dash without a rate, never zero', () => {
		expect(circuitRates(null, null)).toBe('—');
	});
});
