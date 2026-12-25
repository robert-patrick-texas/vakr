/**
 * Which sites get a tile, and what stands in it (E.62 #4 to #6).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import {
	attentionText,
	barParts,
	calmMark,
	deviceSquares,
	inPlace,
	kindLines,
	renewedBoard,
	sameBoard,
	shortAttention,
	siteBoard,
	sizeOf,
	troubleKey
} from './board.ts';
import { calmText, hurtText, placesText } from './board-words.ts';
import { NOBODY, device, many, site, state, trouble } from './testkit.ts';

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

it('gives each of a few chosen sites a tile, the ones in trouble first', () => {
	const sites = [site('Calm', [['OK', 3]]), site('Down', [['Down', 1]], many(1, 'Down'))];
	const board = siteBoard(sites, true);
	expect(board.hurt.map((s) => s.name)).toEqual(['Down', 'Calm']);
	expect(board.calm).toEqual([]);
	expect(siteBoard(sites).hurt.map((s) => s.name)).toEqual(['Down']);
});

it('does not call a site OK where nobody polls', () => {
	expect(calmMark(site('Empty', [])).label).toBe('no device');
	expect(calmMark(site('Mesa', [['OK', 1]])).icon).toBe('✔');
	const works = 'Maintenance (collection continues)';
	expect(calmMark(site('Mesa', [[works, 1]])).label).toBe(works);
});

it('keeps every place while the order is held, and shows trouble where it stands', () => {
	const before = siteBoard([
		site('Bad', [['Down', 1]]),
		site('A', [['OK', 1]]),
		site('B', [['OK', 1]])
	]);
	const now = [
		site('A', [
			['Down', 3],
			['OK', 1]
		]),
		site('B', [['OK', 1]]),
		site('Bad', [['OK', 1]])
	];
	const held = renewedBoard(before, now);
	expect(sameBoard(held, before)).toBe(true);
	expect(sameBoard(held, siteBoard(now))).toBe(false);
	expect(held.hurt.map((s) => [s.name, shortAttention(s.states)])).toEqual([['Bad', 'none of 1']]);
	expect(held.calm[0]?.[1].map((s) => calmMark(s).label)).toEqual(['Down', 'OK']);
	const id = (one: { id: string }) => one.id;
	const squares = inPlace([{ id: 'x' }, { id: 'y' }], [{ id: 'z' }, { id: 'y' }, { id: 'x' }], id);
	expect(squares.map(id)).toEqual(['x', 'y', 'z']);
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

it('never counts what nobody can judge as trouble (invariant 2)', () => {
	expect(attentionText([state('Down', 1), state(NOBODY, 2), state('OK', 3)])).toBe(
		'1 of 6 in trouble, 2 unknown'
	);
	expect(attentionText([state(NOBODY, 2), state('OK', 3)])).toBe('2 of 5 unknown');
	expect(attentionText([state('OK', 3)])).toBeNull();
	const dark = site('Dark', [[NOBODY, 2]]);
	const down = site('Down', [['Down', 1]]);
	expect(hurtText([])).toBe('No site has trouble.');
	expect(hurtText([down, down])).toBe('2 sites have trouble.');
	expect(hurtText([down, dark])).toBe('1 site has trouble. 1 site has devices that are unknown.');
	expect(hurtText([dark, dark])).toBe(
		'No site has trouble. 2 sites have devices that are unknown.'
	);
});

it('counts the sites that have a device, and names the devices without one apart', () => {
	const sites = [
		site('Mesa', [['OK', 3]]),
		site('Elm', [['Down', 1]], many(1, 'Down')),
		site('Depot', []),
		site('', [['OK', 1]])
	];
	expect(placesText(sites)).toBe('5 devices: 4 at 2 sites, 1 without a site.');
	expect(placesText(sites.slice(0, 3))).toBe('4 devices at 2 sites.');
	expect(placesText(sites.slice(3))).toBe('1 device without a site.');
	const calm = siteBoard(sites).calm.flatMap(([, list]) => list);
	expect(calm).toHaveLength(3); // as many squares as the line says
	expect(calmText(calm)).toBe(
		'1 site with no trouble, 1 site without a device, the devices without a site: one square each'
	);
	expect(calmText([site('Mesa', [['OK', 3]])])).toBe('1 site with no trouble: one square each');
});

it('never says that all is well while a device without a site is down', () => {
	const loose = site('', [['Down', 1]], many(1, 'Down'));
	expect(hurtText([loose])).toBe('No site has trouble. Devices without a site have trouble.');
	const down = site('Elm', [['Down', 1]], many(1, 'Down'));
	expect(hurtText([down, loose])).toBe('1 site has trouble. Devices without a site have trouble.');
});
