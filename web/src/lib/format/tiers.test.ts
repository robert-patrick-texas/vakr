/**
 * The three tiers in words (META-011, E.42).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { markerWord, tierSource } from './tiers.ts';

describe('META-011, E.42: tiers in words', () => {
	it('says which tier counts and where it comes from', () => {
		const said = (interest: 'high' | 'secondary' | null, keyword_interest: 'primary' | null) =>
			tierSource({
				interest,
				keyword_interest,
				effective_interest: interest ?? keyword_interest ?? 'secondary'
			});
		expect(said('high', 'primary')).toBe('High priority (marked)');
		expect(said('secondary', 'primary')).toBe('Other (marked)');
		expect(said(null, 'primary')).toBe('Primary (from its description)');
		expect(said(null, null)).toBe('Other (not marked)');
	});

	it('names every label of a row', () => {
		expect(['sticky', 'WAN', 'high', 'primary'].map(markerWord)).toEqual([
			'Sticky',
			'WAN',
			'High priority',
			'Primary'
		]);
	});
});
