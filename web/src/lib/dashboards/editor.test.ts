/**
 * The model of the page editor: defaults, bounds, ordering, and pinning (UI-004, E.31, E.61, E.63 #9).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { DashboardOut, WidgetIn } from '#lib/api/types.ts';
import {
	LIMITS,
	fromDefinition,
	move,
	moveTo,
	newDraft,
	pinInto,
	problems,
	toCreate,
	toPatch
} from './editor.ts';
import { KINDS, kindName, type Kind } from './kinds.ts';
import { emptySection, filters, sectionProblem } from './sections.ts';

const IFACE = '0190a3c4-0000-7000-8000-00000000aaaa';
const SITE = '0190a3c4-0000-7000-8000-00000000bbbb';

/**
 * A stored definition with the given widgets.
 *
 * @param widgets - Its widgets.
 * @returns The definition.
 */
function stored(widgets: WidgetIn[]): DashboardOut {
	return {
		id: '0190a3c4-0000-7000-8000-00000000cccc',
		name: 'NOC',
		description: '',
		refresh_s: 60,
		widgets,
		widget_schema: 4,
		managed_by: 'api',
		visibility: 'private',
		created_by: 'adam',
		created_at: '2026-10-21T12:00:00Z',
		updated_by: 'adam',
		updated_at: '2026-10-21T12:00:00Z',
		version: 3,
		about: 'set'
	};
}

describe('problems (E.31 bounds before saving)', () => {
	it('needs a name, and each widget its interfaces or a filter', () => {
		const draft = newDraft();
		draft.widgets.push(emptySection('pinned_interfaces'), emptySection('device_selection'));
		expect(problems(draft)).toEqual([
			'Give the page a name.',
			'Section 1 (Pinned interfaces): pin at least one interface.',
			'Section 2 (Devices by filters): choose at least one filter.'
		]);
	});
	it('accepts a complete draft; a ranking needs no filter', () => {
		const draft = { ...newDraft(), name: 'NOC' };
		const chosen = emptySection('interface_selection');
		if (chosen.kind === 'interface_selection') chosen.criteria.site_id = SITE;
		draft.widgets.push(chosen, emptySection('ranking'));
		expect(problems(draft)).toEqual([]);
	});
	it('counts the region as a filter (META-014)', () => {
		expect(filters({ region_id: SITE })).toBe(true);
	});
	it('counts the carrier as a filter', () => {
		expect(filters({ wan_only: false })).toBe(false);
		expect(filters({ wan_only: false, carrier: 'Example ISP' })).toBe(true);
	});
	it('counts widgets and rankings against their limits', () => {
		const draft = { ...newDraft(), name: 'NOC' };
		draft.widgets = Array.from({ length: LIMITS.widgets + 1 }, () => emptySection('ranking'));
		expect(problems(draft)).toContain(`At most ${LIMITS.widgets} sections.`);
		expect(problems(draft)).toContain(`At most ${LIMITS.rankings} rankings.`);
	});
});

describe('bodies', () => {
	it('trims names and titles, and a patch carries the version it was based on', () => {
		const top = emptySection('ranking');
		top.title = ' Top ';
		const draft = { ...newDraft(), name: ' NOC ', widgets: [top] };
		expect(toCreate(draft)).toMatchObject({ name: 'NOC', widgets: [{ title: 'Top' }] });
		expect(toPatch(draft, 4)).toMatchObject({ version: 4, name: 'NOC' });
	});
	it('edits a deep copy of the stored definition', () => {
		const definition = stored([
			{ ...emptySection('pinned_interfaces'), interfaces: [IFACE] } as WidgetIn
		]);
		const draft = fromDefinition(definition);
		const first = draft.widgets[0];
		if (first?.kind === 'pinned_interfaces') first.interfaces.push('x');
		expect(definition.widgets[0]).toMatchObject({ interfaces: [IFACE] });
	});
});

describe('move', () => {
	it('moves within the list and leaves it unchanged at the ends', () => {
		expect(move(['a', 'b', 'c'], 0, 1)).toEqual(['b', 'a', 'c']);
		expect(move(['a', 'b', 'c'], 2, -1)).toEqual(['a', 'c', 'b']);
		expect(move(['a', 'b'], 0, -1)).toEqual(['a', 'b']);
		expect(move(['a', 'b'], 1, 1)).toEqual(['a', 'b']);
	});
});

describe('pinInto (Pin to dashboard)', () => {
	const full = {
		...emptySection('pinned_interfaces'),
		interfaces: Array.from({ length: 50 }, (_, n) => `i${n}`)
	};
	it('adds to the first pinned widget with room, with the stored version', () => {
		const result = pinInto(
			stored([{ ...emptySection('pinned_interfaces'), interfaces: ['a'] } as WidgetIn]),
			IFACE
		);
		expect(result).toEqual({
			body: { version: 3, widgets: [expect.objectContaining({ interfaces: ['a', IFACE] })] }
		});
	});
	it('adds a new pinned widget when the others are full', () => {
		const result = pinInto(stored([full as WidgetIn]), IFACE);
		expect('body' in result && result.body.widgets?.[1]).toMatchObject({ interfaces: [IFACE] });
	});
	it('refuses a second pin, and a dashboard without room', () => {
		const once = stored([
			{ ...emptySection('pinned_interfaces'), interfaces: [IFACE] } as WidgetIn
		]);
		expect(pinInto(once, IFACE)).toEqual({ error: 'It is already pinned on NOC.' });
		const packed = stored(Array.from({ length: LIMITS.widgets }, () => full as WidgetIn));
		expect(pinInto(packed, IFACE)).toHaveProperty('error');
	});
});

describe('moveTo (E.49 #17: the pinned list ordered by number)', () => {
	it('puts an item at the place its number gives, counting from 1', () => {
		expect(moveTo(['a', 'b', 'c', 'd'], 3, 1)).toEqual(['d', 'a', 'b', 'c']);
		expect(moveTo(['a', 'b', 'c', 'd'], 0, 3)).toEqual(['b', 'c', 'a', 'd']);
	});
	it('takes a place past either end as that end, and ignores a number that is not whole', () => {
		expect(moveTo(['a', 'b', 'c'], 0, 99)).toEqual(['b', 'c', 'a']);
		expect(moveTo(['a', 'b', 'c'], 2, 0)).toEqual(['c', 'a', 'b']);
		expect(moveTo(['a', 'b', 'c'], 1, Number.NaN)).toEqual(['a', 'b', 'c']);
		expect(moveTo(['a', 'b', 'c'], 1, 1.5)).toEqual(['a', 'b', 'c']);
	});
});

describe('kinds of section (E.61 #4, E.63 #9)', () => {
	const every = Object.keys(KINDS) as Kind[];
	it('gives each kind a new section with a title, a drawing, a width and a height', () => {
		expect(every).toHaveLength(29);
		for (const kind of every) {
			const looks = KINDS[kind].looks?.map(([look]) => look) ?? ['standard'];
			const made = emptySection(kind);
			expect(made).toMatchObject({
				kind,
				title: KINDS[kind].name,
				width: 'full',
				height: 'middle'
			});
			expect(looks).toContain(made.look);
		}
	});
	it('says what a section lacks, and nothing of one that is complete', () => {
		const lacking = every.filter((kind) => sectionProblem(emptySection(kind)) !== null);
		expect(lacking).toEqual([
			'bands',
			'combined',
			'pinned_interfaces',
			'interface_selection',
			'device_selection',
			'site_facts',
			'note'
		]);
		const graphs = { ...emptySection('interface_graphs'), which: 'chosen' } as WidgetIn;
		expect(sectionProblem(graphs)).toBe('choose at least one interface.');
	});
	it('keeps a section about one device off a page for a set', () => {
		const draft = { ...newDraft('set'), name: 'NOC', widgets: [emptySection('ping_graph')] };
		expect(problems(draft)).toEqual([
			'Section 1 (Ping graph): only a page for any device can hold it.'
		]);
		expect(problems({ ...draft, about: 'device' })).toEqual([]);
	});
	it('names a kind that this release does not know', () => {
		expect(kindName('some_new_kind')).toBe('Some new kind');
	});
});
