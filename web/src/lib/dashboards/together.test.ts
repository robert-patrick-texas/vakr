/**
 * What a reader ticks in a list: how many a graph takes, the address, and the section of it (E.81).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { draftWith } from './editor.ts';
import { KINDS } from './kinds.ts';
import { sectionProblem } from './sections.ts';
import { TOGETHER, boundsOf, chosenIn, fits, startsWith, togetherHref } from './together.ts';

const [A, B] = ['0190a3c4-0000-7000-8000-00000000aaaa', '0190a3c4-0000-7000-8000-00000000bbbb'];

describe('graph together (E.81)', () => {
	it('takes 1 to 8 devices and 2 to 12 interfaces', () => {
		expect([0, 1, 8, 9].map((n) => fits('group_delay', n))).toEqual([false, true, true, false]);
		expect([1, 2, 12, 13].map((n) => fits('combined', n))).toEqual([false, true, true, false]);
		expect(boundsOf('group_delay')).toBe('1 to 8 devices');
		expect(boundsOf('combined')).toBe('2 to 12 interfaces');
	});

	it('holds the choice in the address, in its order, each one once', () => {
		const href = togetherHref('combined', [B, A]);
		expect(href).toBe(`/interfaces/together?id=${B}&id=${A}`);
		expect(chosenIn(new URLSearchParams(`${href.split('?')[1]}&id=${B}&id=`))).toEqual([B, A]);
	});

	it('starts a new page with the section filled in, which lacks a name alone', () => {
		for (const kind of ['combined', 'group_delay'] as const) {
			const start = startsWith(new URLSearchParams(`with=${kind}&id=${A}&id=${B}`));
			expect(start).toEqual({ kind, ids: [A, B] });
			const { about, name, widgets } = draftWith(kind, start?.ids ?? []);
			expect([about, name, widgets.length]).toEqual(['set', '', 1]);
			expect(widgets.map(sectionProblem)).toEqual([null]);
			expect(widgets[0]).toMatchObject({ kind, title: KINDS[kind].name });
		}
		expect(draftWith('combined', [A, B]).widgets[0]).toMatchObject({ interfaces: [A, B] });
		expect(draftWith('group_delay', [A]).widgets[0]).toMatchObject({
			devices: [{ by: 'device', id: A, without: false }]
		});
	});

	it('takes no other kind from an address', () => {
		for (const text of ['', 'with=note', 'with=toString', 'about=set'])
			expect(startsWith(new URLSearchParams(text))).toBeNull();
		expect(Object.keys(TOGETHER)).toEqual(['group_delay', 'combined']);
	});
});
