/**
 * Previous and Next go through the list that a person came from (E.62 #21).
 *
 * @packageDocumentation
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TRAIL_ROWS, keepSteps, noteStep, noteTrail, stepsAt, type TrailRow } from './trail.ts';

const kept = new Map<string, string>();
// The browser's history: the test goes to an entry by its name.
const at = (key: string) => vi.stubGlobal('navigation', { currentEntry: { key } });
const ROWS: TrailRow[] = [
	['a', 'x'],
	['b', 'y'],
	['c', 'z']
];
const LIST = { label: 'Worst first at Depot', href: '/sites/1', rows: ROWS };

beforeEach(() => {
	kept.clear();
	vi.stubGlobal('sessionStorage', {
		getItem: (k: string) => kept.get(k) ?? null,
		setItem: (k: string, v: string) => kept.set(k, v)
	});
	at('list');
});

describe('stepsAt', () => {
	it('gives the place and the neighbors in the order of the list', () => {
		noteTrail('device', LIST, 'b');
		at('one');
		expect(stepsAt('device', 'b')).toEqual({
			label: 'Worst first at Depot',
			href: '/sites/1',
			place: 2,
			count: 3,
			before: ['a', 'x'],
			after: ['c', 'z']
		});
		expect(stepsAt('interface', 'b')).toBeNull();
		noteStep('device', 'a');
		at('two');
		expect(stepsAt('device', 'a')?.before).toBeNull();
		at('three');
		expect(stepsAt('device', 'd')).toBeNull();
	});

	it('is for the pages that were opened from the list, and for no other of its rows', () => {
		noteTrail('device', LIST, 'b');
		at('one');
		expect(stepsAt('device', 'b')?.place).toBe(2);
		at('search'); // the same device, and another one, by a search or an address
		expect(stepsAt('device', 'b')).toBeNull();
		expect(stepsAt('device', 'c')).toBeNull();
		at('one'); // Back, or a reload
		expect(stepsAt('device', 'b')?.place).toBe(2);
	});

	it('forgets a row that was pressed and never opened', () => {
		noteTrail('device', LIST, 'b');
		at('search');
		expect(stepsAt('device', 'c')).toBeNull();
		expect(stepsAt('device', 'b')).toBeNull();
	});

	it('shows them on every row where the browser can tell no entry from another', () => {
		vi.stubGlobal('navigation', undefined);
		noteTrail('device', LIST, 'b');
		expect(stepsAt('device', 'c')?.place).toBe(3);
	});
});

describe('keepSteps (UI-017, E.77 #6)', () => {
	const to = (key: string) => () => Promise.resolve(void at(key));

	it('keeps Previous and Next at an entry that a picked range made', async () => {
		noteTrail('device', LIST, 'b');
		at('one');
		expect(stepsAt('device', 'b')?.place).toBe(2);
		await keepSteps('device', 'b', to('picked'));
		await keepSteps('device', 'b', to('picked again'));
		for (const key of ['picked again', 'picked', 'one']) {
			at(key); // Back, twice
			expect(stepsAt('device', 'b')?.place).toBe(2);
		}
		at('search');
		expect(stepsAt('device', 'b')).toBeNull();
	});

	it('gives none to a page that had none', async () => {
		noteTrail('device', LIST, 'b');
		at('search');
		expect(stepsAt('device', 'c')).toBeNull();
		await keepSteps('device', 'c', to('picked'));
		expect(stepsAt('device', 'c')).toBeNull();
	});
});

describe('noteTrail', () => {
	it('notes a bounded number of rows, and is silent about storage that is broken or blocked', () => {
		const rows = Array.from({ length: TRAIL_ROWS + 1 }, (_, i) => [`d${i}`, 'n'] as const);
		noteTrail('device', { label: 'All', href: '/devices', rows }, 'd1');
		expect(stepsAt('device', 'd1')?.count).toBe(TRAIL_ROWS);
		kept.set('vakr.trail.device', '{');
		expect(stepsAt('device', 'd1')).toBeNull();
		vi.stubGlobal('sessionStorage', undefined);
		noteTrail('device', { label: 'All', href: '/devices', rows }, 'd1');
		expect(stepsAt('device', 'd1')).toBeNull();
	});
});
