/**
 * One scale for the delay groups of a page, when the reader asks for it (Appendix E.79).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { SameScale } from './same-scale.svelte.ts';

describe('Same scale (E.79)', () => {
	it('is off at first, and then takes the highest delay of all groups', () => {
		const scale = new SameScale(() => [0, 3], () => '24h'); // prettier-ignore
		scale.note(0, 12);
		scale.note(3, 48);
		expect([scale.offered, scale.on, scale.top]).toEqual([true, false, null]);
		scale.turn();
		expect(scale.top).toBe(48);
		scale.note(3, 9);
		expect(scale.top).toBe(12);
		scale.turn();
		expect(scale.top).toBeNull();
	});

	it('forgets a delay of another range, and a group that was taken off the page', () => {
		let [groups, range] = [[0, 1, 2], '7d'];
		const scale = new SameScale(() => groups, () => range); // prettier-ignore
		scale.turn();
		scale.note(0, 5);
		scale.note(1, 90);
		scale.note(2, 70);
		groups = [0, 2];
		expect(scale.top).toBe(70);
		range = '1h';
		scale.note(0, 5);
		expect(scale.top).toBe(5);
	});

	it('is no choice on a page with one group', () => {
		const scale = new SameScale(() => [1], () => '24h'); // prettier-ignore
		scale.note(1, 5);
		scale.turn();
		expect([scale.offered, scale.top]).toEqual([false, null]);
	});
});
