/**
 * Loss and delay as each collector sees them (MPOS-008, invariant 1; E.62 #3).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { DelayRow } from '#lib/api/types.ts';
import { delayText, delayWords } from './delays.ts';

const row = (...positions: [string, number | null, number | null][]): DelayRow =>
	({
		positions: positions.map(([position, loss_percent, delay_ms]) => ({
			position,
			loss_percent,
			delay_ms
		}))
	}) as DelayRow;

describe('delayWords', () => {
	it('puts two collectors beside each other, and names them', () => {
		expect(delayWords(row(['east', 0, 49.2], ['west', 20, 62.4]))).toEqual({
			loss: '0 / 20% loss',
			delay: '49 / 62 ms',
			from: 'from east / west'
		});
	});

	it('says that a delay is missing where every probe was lost, and never 0', () => {
		expect(delayWords(row(['east', 100, null]))).toEqual({
			loss: '100% loss',
			delay: '—',
			from: 'from east'
		});
		expect(delayWords(row(['east', 100, null], ['west', 0, 1.44])).delay).toBe('— / 1.4 ms');
	});

	it('leaves out a collector that measured nothing', () => {
		expect(delayWords(row(['east', 0, 5], ['west', null, null])).from).toBe('from east');
		const none = { loss: '—', delay: '—', from: 'no collector has a fresh reading' };
		expect(delayWords(row(['west', null, null]))).toEqual(none);
		expect(delayWords(undefined)).toEqual(none);
	});

	it('writes short delays with a decimal', () => {
		expect([0, 1.44, 9.96, 10.4, 261.7].map(delayText)).toEqual([
			'0.0',
			'1.4',
			'10.0',
			'10',
			'262'
		]);
	});
});
