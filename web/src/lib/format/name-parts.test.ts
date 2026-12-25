/**
 * What of a name may go, and what tells two devices apart (E.62 #14).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { nameParts, sharedDomain, type NameParts } from './name-parts.ts';

const DOMAIN = '.net.example.com';
const said = (p: NameParts | undefined) => p && [p.front, p.middle, p.end, p.domain];

describe('sharedDomain', () => {
	it('is what every name with a domain ends in', () => {
		expect(sharedDomain(['a.lab.example.net', 'b.example.net'])).toBe('.example.net');
		expect(sharedDomain(['a.example.net', 'b.example.org'])).toBe('');
		expect(sharedDomain(['core1', 'core2.example.net', 'core3.example.net'])).toBe('.example.net');
		expect(sharedDomain(['core1', 'core2'])).toBe('');
	});

	it('stays where two names would read the same without it, and on what is no domain', () => {
		expect(sharedDomain(['core1', 'core1.example.net'])).toBe('');
		expect(sharedDomain(['192.0.2.10', '198.51.100.10'])).toBe('');
		expect(sharedDomain(['switch.rack4'])).toBe('');
		expect(sharedDomain(['core1.example.net'])).toBe('.example.net');
	});
});

describe('nameParts', () => {
	it('keeps the end where the names differ there', () => {
		const names = ['01', '02'].map((n) => `hou-dc1-distribution-switch-${n}${DOMAIN}`);
		expect(said(nameParts(names).get(names[0] ?? ''))).toEqual([
			...['', 'hou-dc1-distribution-s', 'witch-01', DOMAIN]
		]);
	});

	it('keeps the front where the names differ there, and both where one end is not enough', () => {
		const sites = ['hou', 'dal'].map((s) => `${s}-dc1-distribution-switch-stack`);
		expect(said(nameParts(sites).get(sites[0] ?? ''))).toEqual([
			...['h', 'ou-dc1-distribution-switch-stack', '', '']
		]);
		const both = ['a-01', 'a-02', 'b-01'].map((n) => {
			const [bank, number] = n.split('-');
			return `houston-dc1-bank-${bank}-distribution-switch-${number}-mgmt-port`;
		});
		const parts = nameParts(both);
		const seen = both.map((n) => `${parts.get(n)?.front}…${parts.get(n)?.end}`);
		expect(new Set(seen).size).toBe(3);
	});

	it('never makes two different names look the same, however much is cut', () => {
		const names = Array.from({ length: 60 }, (_, i) => {
			const role = ['core-rtr', 'access-switch', 'wan-rtr'][i % 3];
			return `site-${i % 7}-building-${i % 5}-${role}-${String(i).padStart(3, '0')}${DOMAIN}`;
		});
		const parts = nameParts(names);
		const least = names.map((n) => {
			const p = parts.get(n);
			return `${p?.front}${p?.middle ? '…' : ''}${p?.end}`;
		});
		expect(new Set(least).size).toBe(names.length);
		for (const n of names) expect(said(parts.get(n))?.join('')).toBe(n);
	});

	it('leaves a short name whole', () => {
		expect(said(nameParts(['hou-acc-05']).get('hou-acc-05'))).toEqual(['', '', 'hou-acc-05', '']);
	});
});
