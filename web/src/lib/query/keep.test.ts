/**
 * Old data stays on the screen only for the same subject (UI-013, UI-015, E.63 #8).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { keepAmong, keepEach, keepSame, keepWhole } from './keep.ts';
import { dashboardViewQuery } from './reads-dashboards.ts';
import { interfaceGraphQuery, reachabilityQuery, timelineQuery } from './reads-history.ts';
import { reviewsQuery } from './reads-catalog.ts';
import { sectionQuery, siteLatencyQuery } from './reads-page.ts';
import * as graphs from './reads-sections.ts';
import { deviceInterfacesQuery, hardwareHistoryQuery } from './reads.ts';

const WINDOW = { start: '2026-12-24T10:00:00Z', end: '2026-12-24T11:00:00Z' };
const board = { id: 'page', version: 1 };
const part = { board, number: 0, offset: 0, moment: 'now' };
/** Each read about one subject, for two of them. */
const READS: Record<string, (id: string) => object> = {
	'the pings of a device': (id) => reachabilityQuery(id, { range: '24h' }),
	'the interfaces of a device': (id) => deviceInterfacesQuery(id, {}),
	'the hardware changes of a device': (id) => hardwareHistoryQuery(id, null),
	'the identity reviews of a device': (id) => reviewsQuery(id, null),
	'a graph of an interface': (id) => interfaceGraphQuery(id, 'traffic', { range: '24h' }),
	'the states of an interface': (id) => timelineQuery(id, { range: '24h' }),
	'a page for any device': (id) => dashboardViewQuery('page', null, id),
	'a part of a section': (id) => sectionQuery({ ...part, device: id }),
	'the pings of a group': (id) => graphs.pingsQuery([id], WINDOW, 150, id),
	'the pings on a custom page': (id) => graphs.pingsOfDevice(id, WINDOW, 150),
	'the traffic of a group': (id) => graphs.trafficsQuery([id], WINDOW, 150, null, id),
	'the errors of several interfaces': (id) => graphs.portsQuery('errors', [id], WINDOW, 150, null),
	'the packets of an interface': (id) => graphs.portQuery('packets', id, WINDOW, 150, null),
	'the states on a custom page': (id) => graphs.stateQuery(id, WINDOW, null),
	'the volume of circuits': (id) =>
		graphs.volumesQuery([id], { window: WINDOW, preset: null }, null),
	'the latency of a site': (id) => siteLatencyQuery(id, 'now')
};

describe('the last answer while the next one loads', () => {
	it('stays for the same device, and goes for another one', () => {
		const keep = keepSame(['reachability', 'rtr-02', { range: '6h' }], 2);
		expect(keep('old', { queryKey: ['reachability', 'rtr-02', { range: '24h' }] })).toBe('old');
		expect(keep('old', { queryKey: ['reachability', 'rtr-01', { range: '6h' }] })).toBeUndefined();
		expect(keep('old', undefined)).toBeUndefined();
	});
	it('stays for a group that has the device, seen by the same collector', () => {
		const keep = keepAmong(['traffics', ['a', 'b'], 'east', { end: 2 }], 1, 'a');
		expect(keep('old', { queryKey: ['traffics', ['c', 'a'], 'east', { end: 1 }] })).toBe('old');
		expect(keep('old', { queryKey: ['traffics', ['c', 'd'], 'east', {}] })).toBeUndefined();
		expect(keep('old', { queryKey: ['traffics', ['a', 'b'], 'west', {}] })).toBeUndefined();
	});
	it('stays for each device of a set until its own answer is there', () => {
		const show = keepEach<{ id: string; at: number }>((one) => one.id);
		const [a1, b1, a2] = [{ id: 'a', at: 1 }, { id: 'b', at: 1 }, { id: 'a', at: 2 }]; // prettier-ignore
		expect(show('', ['a', 'b'], [a1, b1], false)).toEqual([a1, b1]);
		expect(show('', ['b', 'a', 'c'], [a2], true)).toEqual([b1, a2]);
		// The answers are there: what they leave out is gone. Another scope starts anew.
		expect(show('', ['b', 'a'], [a2], false)).toEqual([a2]);
		expect(show('west', ['a'], [], true)).toEqual([]);
	});
});

describe('the answers that are added up', () => {
	it('are always of one window: the last whole set, until the next one is whole', () => {
		const show = keepWhole<string>();
		expect(show('east', ['a 24h', undefined])).toBeUndefined();
		expect(show('east', ['a 24h', 'b 24h'])).toEqual(['a 24h', 'b 24h']);
		expect(show('east', ['a 30d', undefined])).toEqual(['a 24h', 'b 24h']);
		expect(show('east', ['a 30d', 'b 30d'])).toEqual(['a 30d', 'b 30d']);
		expect(show('west', ['a 30d', undefined])).toBeUndefined();
	});
});

describe('the volume of a window (E.80 #4)', () => {
	const at = (end: string, preset: '1h' | '24h' | null) =>
		graphs.volumesQuery(['a'], { window: { ...WINDOW, end }, preset }, null);
	const { placeholderData } = at(WINDOW.end, '1h');
	const kept = (before: ReturnType<typeof at>) => placeholderData('old' as never, before);
	it('stays for a refresh, and goes with another range: its octets are not those of this one', () => {
		expect(kept(at('2026-12-24T10:59:00Z', '1h'))).toBe('old');
		expect(kept(at(WINDOW.end, '24h'))).toBeUndefined();
		expect(kept(at(WINDOW.end, null))).toBeUndefined();
	});
});

describe('no read keeps the answer of another device (E.63 #8)', () => {
	it.each(Object.entries(READS))('%s', (_name, read) => {
		type Read = {
			queryKey: readonly unknown[];
			placeholderData?: (d: string, q: object) => unknown;
		};
		const [one, other] = [read('one'), read('other')] as [Read, Read];
		expect(one.placeholderData?.('old', other)).toBeUndefined();
	});
});
