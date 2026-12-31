/**
 * A device that is missing from a graph of several is named (UI-014, invariant 2; Appendix E.79).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { deviceNotes } from './device-notes.ts';

const one = (device: string, reason: string | null = null) => ({
	...{ device, reason, available: reason === null, truncated: false }
});

describe('the notes of a graph of several devices (E.79)', () => {
	it('names the devices that are not drawn, each reason once', () => {
		const views = [one('rtr-1'), one('rtr-2', 'locked'), one('rtr-3', 'locked'), one('rtr-4')];
		expect(deviceNotes(views, ['rtr-5'])).toEqual([
			'rtr-2, rtr-3: Not available: locked.',
			'rtr-5: could not be read.'
		]);
	});

	it('names nobody where one reason holds for all, and says nothing of a whole answer', () => {
		expect(deviceNotes([one('rtr-1', 'locked'), one('rtr-2', 'locked')], [])).toEqual(['Not available: locked.']); // prettier-ignore
		expect(deviceNotes([one('rtr-1')], ['rtr-2'])).toEqual(['rtr-2: could not be read.']);
		expect(deviceNotes([one('rtr-1')], [])).toEqual([]);
	});
});
