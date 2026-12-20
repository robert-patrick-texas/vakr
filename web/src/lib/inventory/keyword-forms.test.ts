/**
 * The Keywords page's form: bodies, checks and words (META-012, E.48).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { KeywordOut } from '#lib/api/types.ts';
import {
	blankKeyword,
	gives,
	keywordDraft,
	keywordProblem,
	toKeywordBody
} from './keyword-forms.ts';

const stored: KeywordOut = {
	id: '0190a0b0-0000-7000-8000-000000000001',
	source: 'database',
	text: 'shutdown',
	match: 'contains',
	match_case: false,
	interest: 'ignored',
	tag: null,
	wan_circuit: false,
	sticky: false,
	matches: 3,
	version: 2,
	updated_at: '2026-01-05T12:00:00Z'
};

describe('keyword form bodies (E.48)', () => {
	it('sends Match case only with word and contains, and trims the text', () => {
		const d = {
			...blankKeyword(),
			text: ' CKT[0-9]+ ',
			match: 'pattern' as const,
			match_case: true
		};
		expect(toKeywordBody({ ...d, tag: 'ckt' })).toMatchObject({
			text: 'CKT[0-9]+',
			match_case: false,
			tag: 'ckt',
			interest: null
		});
	});

	it('round-trips a stored keyword', () => {
		expect(toKeywordBody(keywordDraft(stored))).toEqual({
			text: 'shutdown',
			match: 'contains',
			match_case: false,
			interest: 'ignored',
			tag: null,
			wan_circuit: false,
			sticky: false
		});
	});
});

describe('keyword form checks and words (E.48)', () => {
	it('refuses an empty text, a word with a space, and a keyword that gives nothing', () => {
		expect(keywordProblem(blankKeyword())).toBe('Type a word, a text or a pattern.');
		const spaced = { ...blankKeyword(), text: 'two words', tag: 'x' };
		expect(keywordProblem(spaced)).toBe(
			'A word is letters and digits only. Use Contains for more.'
		);
		expect(keywordProblem({ ...blankKeyword(), text: 'spare' })).toBe(
			'Set a tier, a tag or the WAN page.'
		);
		expect(keywordProblem({ ...spaced, match: 'contains' })).toBeNull();
		expect(keywordProblem({ ...spaced, match: 'contains', text: 'x'.repeat(65) })).toBe(
			'64 characters at most.'
		);
	});

	it('says what a keyword gives', () => {
		expect(gives(stored)).toBe('Ignored');
		expect(gives({ interest: 'primary', tag: 'isp', wan_circuit: true, sticky: false })).toBe(
			'Primary, tag isp, WAN page'
		);
		expect(gives({ interest: null, tag: null, wan_circuit: false, sticky: false })).toBe('–');
	});
});
