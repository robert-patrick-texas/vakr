/**
 * Sections: what a change of a choice takes along, how a section is named, and when it waits (E.63 #2,
 * #9, #14).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { DashboardView, WidgetIn, WidgetView } from '#lib/api/types.ts';
import { placedSections } from './placed.ts';
import { roomOf, staysDrawn } from './rooms.ts';
import { emptySection, lookChange, showsStates, withWhich } from './sections.ts';

describe('a change of one choice (E.63 #9)', () => {
	it('shows all devices in squares and strips, where one for a site would hide the others', () => {
		expect(lookChange('devices', 'squares')).toEqual({ look: 'squares', per_site: 'all' });
		expect(lookChange('devices', 'strips')).toEqual({ look: 'strips', per_site: 'all' });
		expect(['squares', 'strips', 'map', 'bars'].map(showsStates)).toEqual([
			true,
			true,
			false,
			false
		]);
		expect(lookChange('devices', 'map')).toEqual({ look: 'map' });
		expect(lookChange('bands', 'three')).toEqual({ look: 'three' });
	});
	it('brings the devices and the interfaces back when the rule changes back', () => {
		const devices = [{ by: 'pattern', text: 'hou-*', without: false }];
		const first = { ...emptySection('interface_table'), devices } as WidgetIn;
		const one = withWhich(first, 'chosen', {});
		expect(one.widget).toMatchObject({ which: 'chosen', devices: [], interfaces: [] });
		const chosen = { ...one.widget, interfaces: ['a', 'b'] } as WidgetIn;
		const back = withWhich(chosen, 'all', one.aside);
		expect(back.widget).toMatchObject({ which: 'all', devices, interfaces: [] });
		const again = withWhich(back.widget, 'chosen', back.aside);
		expect(again.widget).toMatchObject({ devices: [], interfaces: ['a', 'b'] });
		// Between two rules for devices nothing moves.
		expect(withWhich(first, 'wan', {}).widget).toMatchObject({ which: 'wan', devices });
	});
});

describe('the key of a section (E.63 #14)', () => {
	const widget = (title: string, look = 'radar') =>
		({ kind: 'devices', title, look, width: 'full', height: 'low' }) as unknown as WidgetView;
	const page = (...widgets: WidgetView[]) =>
		placedSections({ dashboard_id: 'p', widgets } as unknown as DashboardView);

	it('goes with the section when another person moves it', () => {
		const [a, b, c] = [widget('A'), widget('B'), widget('A', 'map')];
		const before = new Map(page(a, b, c).map((s) => [s.view, s.key]));
		for (const s of page(c, a, b)) expect(s.key).toBe(before.get(s.view));
		const twins = page(a, a).map((s) => s.key);
		expect(new Set(twins).size).toBe(2);
	});
});

describe('a section waits for the window (E.63 #2)', () => {
	it('has room before it is drawn, and a plot goes away again', () => {
		const graphs = ['devices', 'ping_graph', 'bands', 'combined', 'group_delay'];
		expect(graphs.some(staysDrawn)).toBe(false);
		expect(['interface_table', 'note', 'head', 'site_graphs'].every(staysDrawn)).toBe(true);
		const plot = { kind: 'devices', selection: null, height: 'low', interfaces: [], device_rows: [], sites: [], collectors: [] }; // prettier-ignore
		expect(roomOf(plot as unknown as WidgetView)).toBeGreaterThan(360);
		const group = (devices: number) =>
			roomOf({ ...plot, kind: 'group_delay', selection: { devices: Array(devices) } } as unknown as WidgetView); // prettier-ignore
		expect(group(8) - group(4)).toBe(4 * 16);
	});
});
