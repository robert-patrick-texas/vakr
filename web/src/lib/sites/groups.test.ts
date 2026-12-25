/**
 * The list of a site that folds, and its orders (E.62 #10 and #12).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import { folded, kindText, refreshed, sameOrder, sorted } from './groups.ts';
import { device } from './testkit.ts';

const large = [
	device('rtr1', 'Down', { kind: 'router', key_device: true }),
	...Array.from({ length: 6 }, (_, i) => device(`acc${i + 1}`, 'Down')),
	device('fw1', 'Packet loss', { kind: 'firewall' }),
	device('core1', 'OK', { key_device: true }),
	...Array.from({ length: 30 }, (_, i) => device(`sw${i + 1}`)),
	device('odd', 'OK', { kind: null })
];

it('is one list up to 30 devices', () => {
	const rows = Array.from({ length: 30 }, (_, i) => device(`sw${i + 1}`));
	expect(folded(rows, 'worst', '').map((g) => [g.title, g.rows.length])).toEqual([[null, 30]]);
});

it('puts trouble first, joins more than five of a kind, then the key devices and the kinds', () => {
	expect(folded(large, 'worst', '').map((g) => [g.title, g.rows.length])).toEqual([
		[null, 1],
		['6 switches', 6],
		[null, 1],
		[null, 1],
		['30 switches', 30],
		['1 device, kind not known', 1]
	]);
	const five = large.filter((r) => r.name !== 'acc6');
	expect(folded(five, 'name', '')[0]?.rows).toHaveLength(7);
});

it('gives the devices that nobody polls lines of their own, also the key devices among them', () => {
	const rows = [
		...large,
		...Array.from({ length: 2 }, (_, i) => device(`m${i}`, 'Maintenance (collection continues)')),
		device('k9', 'Disabled', { key_device: true }),
		device('off', 'Disabled')
	];
	const parts = folded(rows, 'worst', '');
	expect(parts.slice(-3).map((g) => [g.title, g.rows[0]?.status.label])).toEqual([
		['1 device, kind not known', 'OK'],
		['2 devices', 'Maintenance (collection continues)'],
		['2 devices', 'Disabled']
	]);
	expect(parts.find((g) => g.heading)?.rows.map((r) => r.name)).toEqual(['core1']);
});

it('finds in every part, by name and by address', () => {
	const found = folded(large, 'worst', 'ACC2 ');
	expect(found.flatMap((g) => g.rows.map((r) => r.name))).toEqual(['acc2']);
	expect(folded(large, 'worst', 'nothing')).toEqual([]);
});

it('orders by key device, number and natural name', () => {
	const rows = [
		device('b10'),
		device('b2'),
		device('z', 'OK', { place: 5 }),
		device('k', 'OK', { key_device: true })
	];
	expect(sorted(rows, 'ours').map((r) => r.name)).toEqual(['k', 'z', 'b2', 'b10']);
	expect(sorted(rows, 'name').map((r) => r.name)).toEqual(['b2', 'b10', 'k', 'z']);
});

it('holds the order while the values change', () => {
	const before = folded([device('a', 'Down'), device('b')], 'worst', '');
	const now = [device('b', 'Down'), device('a')];
	const held = refreshed(before, now);
	expect(held[0]?.rows.map((r) => [r.name, r.status.label])).toEqual([
		['a', 'OK'],
		['b', 'Down']
	]);
	expect(sameOrder(held, folded(now, 'worst', ''))).toBe(false);
	expect(sameOrder(held, before)).toBe(true);
	// A device that left the site goes, unless somebody types in a box of it.
	expect(refreshed(before, [device('b')])[0]?.rows.map((r) => r.name)).toEqual(['b']);
	expect(refreshed(before, [device('b')], ['a'])[0]?.rows.map((r) => r.name)).toEqual(['a', 'b']);
});

it('writes kinds in words', () => {
	expect([
		kindText(1, 'router'),
		kindText(2, 'wireless-controller'),
		kindText(3, 'switch')
	]).toEqual(['1 router', '2 wireless controllers', '3 switches']);
});
