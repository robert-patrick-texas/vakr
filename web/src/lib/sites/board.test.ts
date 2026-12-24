/**
 * Which sites get a tile, and what stands in it (E.62 #4 to #6).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import {
	barParts,
	calmMark,
	deviceSquares,
	kindLines,
	siteBoard,
	sizeOf,
	troubleKey
} from './board.ts';
import { device, many, site, state, trouble } from './testkit.ts';

it('puts the most devices Down first, and the others by their size', () => {
	const board = siteBoard([
		site('Loss', [['Packet loss', 9]], many(9, 'Packet loss')),
		site('Down', [['Down', 1]], many(1, 'Down')),
		site('Large', [['OK', 300]]),
		site('Small', [['OK', 3]]),
		site('Empty', [])
	]);
	expect(board.hurt.map((s) => s.name)).toEqual(['Down', 'Loss']);
	expect(board.calm.map(([size, list]) => [size, list.map((s) => s.name)])).toEqual([
		['many', ['Large']],
		['few', ['Small', 'Empty']]
	]);
	expect([11, 12, 60, 61].map(sizeOf)).toEqual(['few', 'dozens', 'dozens', 'many']);
});

it('does not call a site OK where nobody polls', () => {
	expect(calmMark(site('Empty', [])).label).toBe('no device');
	expect(calmMark(site('Mesa', [['OK', 1]])).icon).toBe('✔');
});

it('draws the trouble first, and takes it from the newer read', () => {
	const mesa = site(
		'Mesa',
		[
			['Down', 1],
			['OK', 2]
		],
		[trouble('b', 'Down')]
	);
	const rows = [device('a', 'Packet loss'), device('b'), device('c')];
	const squares = deviceSquares(mesa, rows);
	expect(squares.map((s) => [s.name, s.trouble])).toEqual([
		['b', true],
		['a', false],
		['c', false]
	]);
	expect(deviceSquares(mesa, undefined).map((s) => s.name)).toEqual(['b']);
});

it('draws up to 8 devices of a kind at a large site, else their number', () => {
	const few = site(
		'Mesa',
		[
			['Down', 8],
			['OK', 100]
		],
		many(8, 'Down')
	);
	expect(kindLines(few)[0]?.squares).toHaveLength(8);
	const lots = site(
		'Mesa',
		[
			['Down', 9],
			['OK', 100]
		],
		many(9, 'Down')
	);
	expect(kindLines(lots)[0]).toMatchObject({
		squares: null,
		states: [{ label: 'Down', count: 9 }]
	});
});

it('keeps one device of 520 in sight on the bar', () => {
	const parts = barParts([state('Down', 1), state('OK', 519)]);
	expect(parts.map((p) => p.share)).toEqual([10.4, 519]);
});

it('asks for the names again only when the trouble changed', () => {
	const one = site(
		'Mesa',
		[
			['Down', 1],
			['OK', 2]
		],
		[trouble('b', 'Down')]
	);
	expect(troubleKey(one)).toBe(troubleKey({ ...one }));
	expect(troubleKey(one)).not.toBe(troubleKey(site('Mesa', [['OK', 3]])));
});
