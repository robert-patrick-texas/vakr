/**
 * Names in the narrow place beside a ping strip (Appendix E.79; UI-011).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { stripNames } from './strip-names.ts';

const letters = (text: string) => text.length;

describe('the names beside the strips of a group (E.79)', () => {
	const cut = (...names: string[]) => stripNames(names, 9, letters);

	it('leaves names that fit as they are', () => {
		expect(cut('core1', 'core2')).toEqual(['core1', 'core2']);
	});

	it('leaves out the words that all of them share, at the start and at the end', () => {
		expect(cut('hou-acc-20', 'hou-acc-21')).toEqual(['…20', '…21']);
		expect(cut('aus-rtr-01.example.net', 'dal-rtr-01.example.net')).toEqual(['aus…', 'dal…']);
		expect(cut('hou-core-01.net', 'hou-rtr-01.net')).toEqual(['…core…', '…rtr…']);
	});

	it('keeps the end of a name that is still too long', () => {
		expect(cut('hou-distribution-01', 'hou-distribution-02', 'hou-rtr-1')).toEqual([
			'…ution-01',
			'…ution-02',
			'…rtr-1'
		]);
		expect(cut('a-very-long-name')).toEqual(['…ong-name']);
	});

	it('tells apart the devices of two sites that have the same number', () => {
		const sites = ['hou-rtr-01', 'hou-rtr-02', 'dal-rtr-01', 'dal-rtr-02'];
		expect(stripNames(sites, 7, letters)).toEqual(['hou-…01', 'hou-…02', 'dal-…01', 'dal-…02']);
		const long = ['houston-edge-1a', 'dallas-edge-1a', 'austin-core-2a', 'austin-core-1a'];
		expect(new Set(stripNames(long, 7, letters)).size).toBe(4);
	});

	it('tells apart a name that another one begins with', () => {
		expect(cut('mesa-switch', 'mesa-switch-2')).toEqual(['…switch', '…switch-2']);
	});
});
