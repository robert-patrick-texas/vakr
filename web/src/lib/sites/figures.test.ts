/**
 * The devices by state as figures: no state of the API is lost (E.62 #7).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import type { StateCount } from '#lib/api/types.ts';
import { stateFigures } from './figures.ts';

const count = (label: string, color: string, bucket: string, n = 1): StateCount => ({
	label,
	color,
	bucket,
	icon: '',
	count: n
});

it('puts every state under one figure, with its own count', () => {
	const figures = stateFigures([
		count('Down', 'red', 'attention', 7),
		count('Unknown — no fresh observation', 'amber', 'attention'),
		count('Packet loss', 'amber', 'attention', 2),
		count('SNMP failing', 'amber', 'attention', 3),
		count('OK', 'green', 'active', 40),
		count('Maintenance (collection continues)', 'gray', 'offline', 2),
		count('Disabled', 'gray', 'offline', 5)
	]);
	expect(figures.map((f) => [f.name, f.count, f.note])).toEqual([
		['Down', 7, 'no answer'],
		['Degraded', 5, '2 Packet loss, 3 SNMP failing'],
		['Unknown', 1, 'no fresh observation'],
		['Maintenance', 2, 'collection continues'],
		['OK', 40, 'of 60'],
		['Not polled', 5, 'Disabled']
	]);
	expect(figures.map((f) => f.state)).toEqual([
		...['down', 'degraded', 'unknown', 'maintenance', 'ok', 'not_polled']
	]);
	expect(figures.reduce((n, f) => n + f.count, 0)).toBe(60);
});

it('says none where a figure has no device', () => {
	expect(stateFigures([]).map((f) => [f.count, f.note])).toEqual(Array(6).fill([0, 'none']));
});
