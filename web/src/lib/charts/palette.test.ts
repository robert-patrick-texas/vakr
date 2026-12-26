/**
 * What a line measures and its direction decide its colour (UI-018, 12.6; Appendix E.70).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { seriesColor, type Palette } from './palette.ts';

describe('E.70: the colour of a line says what it measures', () => {
	const names = ['inbound', 'outbound', 'errorsIn', 'errorsOut', 'dropsIn', 'dropsOut', 'muted'];
	const palette = {
		...Object.fromEntries(names.map((name) => [name, name])),
		other: ['third', 'fourth']
	} as unknown as Palette;

	it.each([
		['in_bps', 'inbound'],
		['out_bps', 'outbound'],
		['in_util', 'inbound'],
		['out_errors', 'errorsOut'],
		['in_errors', 'errorsIn'],
		['in_discards', 'dropsIn'],
		['out_discards', 'dropsOut']
	])('%s takes %s', (metric, colour) => {
		expect(seriesColor(metric, 0, palette)).toBe(colour);
	});

	it('gives lines without a direction their colours in order', () => {
		expect([0, 1, 2].map((i) => seriesColor('duration', i, palette))).toEqual([
			'third',
			'fourth',
			'third'
		]);
		expect(seriesColor('duration', 0, { ...palette, other: [] })).toBe('muted');
	});
});
