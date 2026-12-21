/**
 * A status line's sentences, one space apart (UI-011, E.50).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { sentences } from './sentences.ts';

describe('E.50: status lines', () => {
	it('puts one space between two sentences', () => {
		expect(sentences('2 selected.', 'Changed 2; 0 already so.')).toBe(
			'2 selected. Changed 2; 0 already so.'
		);
	});

	it('leaves out a sentence that is not there', () => {
		expect(sentences('0 selected.', null)).toBe('0 selected.');
		expect(sentences('0 selected.', undefined, false, '')).toBe('0 selected.');
		expect(sentences()).toBe('');
	});
});
