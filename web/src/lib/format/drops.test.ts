/**
 * The drops of a ranking's row: no missing count reads as 0, and each says why (E.57 #15).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { dropsText } from './drops.ts';

describe('E.57 #15: the drops beside the errors', () => {
	it.each([
		[0, 0, null, 'drops 0 / 0'],
		[0, 90, null, 'drops 0 / 90'],
		[null, null, 'not supported', 'drops not supported'],
		[null, null, 'not measured', 'drops not measured'],
		[5, null, 'not supported', 'drops 5 / — not supported'],
		[null, null, null, 'drops unavailable']
	])('%s and %s, %s: %s', (inbound, outbound, reason, text) => {
		expect(
			dropsText({ in_discards: inbound, out_discards: outbound, discards_reason: reason })
		).toBe(text);
	});
});
