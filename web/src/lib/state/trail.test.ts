/**
 * Previous and Next go through the list that a person came from (E.62 #21).
 *
 * @packageDocumentation
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TRAIL_ROWS, noteTrail, stepsAt } from './trail.ts';

const kept = new Map<string, string>();
beforeEach(() => {
	kept.clear();
	vi.stubGlobal('sessionStorage', {
		getItem: (k: string) => kept.get(k) ?? null,
		setItem: (k: string, v: string) => kept.set(k, v)
	});
});

describe('stepsAt', () => {
	it('gives the place and the neighbors in the order of the list', () => {
		noteTrail('device', { label: 'Worst first at Depot', href: '/sites/1', rows: [['a', 'x'], ['b', 'y'], ['c', 'z']] }); // prettier-ignore
		expect(stepsAt('device', 'b')).toEqual({
			label: 'Worst first at Depot',
			href: '/sites/1',
			place: 2,
			count: 3,
			before: ['a', 'x'],
			after: ['c', 'z']
		});
		expect(stepsAt('device', 'a')?.before).toBeNull();
		expect(stepsAt('device', 'd')).toBeNull();
		expect(stepsAt('interface', 'b')).toBeNull();
	});

	it('notes a bounded number of rows, and is silent about storage that is broken or blocked', () => {
		const rows = Array.from({ length: TRAIL_ROWS + 1 }, (_, i) => [`d${i}`, 'n'] as const);
		noteTrail('device', { label: 'All', href: '/devices', rows });
		expect(stepsAt('device', 'd1')?.count).toBe(TRAIL_ROWS);
		kept.set('vakr.trail.device', '{');
		expect(stepsAt('device', 'd1')).toBeNull();
		vi.stubGlobal('sessionStorage', undefined);
		noteTrail('device', { label: 'All', href: '/devices', rows });
		expect(stepsAt('device', 'd1')).toBeNull();
	});
});
