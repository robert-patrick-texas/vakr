/**
 * The four tiers in words (META-011, E.42, E.45).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { GRAPHED_TIERS, TIERS, markerWord, tierSource } from './tiers.ts';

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

	it('names the keyword that ignores an interface (E.48)', () => {
		const a = {
			interest: null,
			keyword_interest: 'ignored',
			effective_interest: 'ignored'
		} as const;
		expect(tierSource({ ...a, keyword: 'shutdown' })).toBe('Ignored (by keyword shutdown)');
		expect(tierSource({ ...a, interest: 'primary', effective_interest: 'primary' })).toBe(
			'Primary (marked)'
		);
	});

	it('names every label of a row', () => {
		expect(['sticky', 'WAN', 'high', 'primary', 'ignored'].map(markerWord)).toEqual([
			'Sticky',
			'WAN',
			'High priority',
			'Primary',
			'Ignored'
		]);
	});

	it('keeps Ignored out of the tiers that have graphs (E.45 #18)', () => {
		expect(GRAPHED_TIERS).toEqual(['high', 'primary', 'secondary']);
		expect(TIERS.ignored).toBe('Ignored');
	});
});

describe('META-012, E.52: a policy rule in words', () => {
	it('META-012, E.52: names a policy rule after a mark and a keyword', () => {
		const a = { interest: null, keyword_interest: null, rule_interest: 'high' } as const;
		expect(tierSource({ ...a, effective_interest: 'high' })).toBe(
			'High priority (by a policy rule)'
		);
		expect(tierSource({ ...a, keyword_interest: 'primary', effective_interest: 'primary' })).toBe(
			'Primary (from its description)'
		);
		expect(tierSource({ ...a, interest: 'secondary', effective_interest: 'secondary' })).toBe(
			'Other (marked)'
		);
		const circuit = { ...a, keyword_interest: 'ignored', rule_interest: 'primary' } as const;
		expect(tierSource({ ...circuit, effective_interest: 'primary' })).toBe(
			'Primary (by a policy rule)'
		);
	});
});
