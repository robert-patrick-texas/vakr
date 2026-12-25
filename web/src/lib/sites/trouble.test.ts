/**
 * The devices in trouble as lines (E.62 #2).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import { NOBODY, many, site, trouble } from './testkit.ts';
import { atSites, lineSince, renewedLines, sameLines, troubleLines } from './trouble.ts';

it('joins three devices of one site with one fault, and names fewer one by one', () => {
	const lines = troubleLines([
		site('Elm', [['Packet loss', 2]], [trouble('e1', 'Packet loss'), trouble('e2', 'Packet loss')]),
		site('Mesa', [['Down', 171]], many(171, 'Down')),
		site('Fern', [['OK', 5]])
	]);
	expect(lines.map((l) => [l.kind, l.count])).toEqual([
		['site', 171],
		['device', 1],
		['device', 1]
	]);
	expect(lines[0]?.named).toHaveLength(12);
});

it('says how many have no name in the answer', () => {
	const rows = [...many(11, 'Down'), trouble('x', 'Packet loss')];
	const [, one, rest] = troubleLines([
		site(
			'Mesa',
			[
				['Down', 40],
				['Packet loss', 2]
			],
			rows
		)
	]);
	expect([one?.kind, rest?.kind, rest?.count]).toEqual(['device', 'rest', 1]);
});

it('puts what nobody can judge in one line over all sites, and last', () => {
	const lines = troubleLines([
		site('Elm', [[NOBODY, 2]], [trouble('e1', NOBODY), trouble('e2', NOBODY)]),
		site(
			'Mesa',
			[
				[NOBODY, 1],
				['Packet loss', 1]
			],
			[trouble('m1', NOBODY), trouble('m2', 'Packet loss')]
		)
	]);
	expect(lines.map((l) => [l.kind, l.count])).toEqual([
		['device', 1],
		['unknown', 3]
	]);
	expect(lines[1]).toMatchObject({ sites: 2 });
	// The devices without a site are at none.
	const loose = site('', [[NOBODY, 3]], many(3, NOBODY));
	const [line] = troubleLines([loose]);
	expect(line).toMatchObject({ kind: 'unknown', sites: 0 });
	expect([0, 1, 3].map(atSites)).toEqual(['without a site', 'at 1 site', 'at 3 sites']);
});

it('never joins the devices without a site', () => {
	const lines = troubleLines([site('', [['Down', 4]], many(4, 'Down'))]);
	expect(lines.map((l) => l.kind)).toEqual(['device', 'device', 'device', 'device']);
});

it('gives the first time that is known, and none where nobody knows it', () => {
	const at = (t: string) => trouble(t, 'Down', { status_since: t });
	const rows = [at('2026-12-24T15:00:00Z'), at('2026-12-24T14:00:00Z'), trouble('n', 'Down')];
	const [line] = troubleLines([site('Mesa', [['Down', 3]], rows)]);
	expect(line && lineSince(line)).toBe('2026-12-24T14:00:00Z');
	const [none] = troubleLines([site('Mesa', [['Down', 1]], many(1, 'Down'))]);
	expect(none && lineSince(none)).toBeNull();
});

it('moves no line while the order is held: what is over stays, marked, and what is new stands last', () => {
	const at = (rows: [string, string][]) =>
		troubleLines([
			site(
				'Elm',
				rows.map(([, label]) => [label, 1]),
				rows.map(([name, label]) => trouble(name, label))
			)
		]);
	const before = at([
		['a', 'Down'],
		['b', 'Packet loss']
	]);
	const now = at([
		['c', 'Packet loss'],
		['b', 'Down']
	]);
	const held = renewedLines(before, now);
	expect(held.map((l) => [l.key, l.state.label, l.gone ?? false])).toEqual([
		['a', 'Down', true],
		['b', 'Down', false],
		['c', 'Packet loss', false]
	]);
	expect(sameLines(held, now, () => false)).toBe(false);
	expect(sameLines(renewedLines(before, before), before, () => true)).toBe(true);
});
