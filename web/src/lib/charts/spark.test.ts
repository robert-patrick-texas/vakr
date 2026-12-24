/**
 * A list row's recent graph has words for what it shows: its span, its last values and when,
 * and its gaps, never read as 0 (DASH-001, UI-010, 12.8).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphView, Series } from '#lib/api/types.ts';
import { spanText, sparkText } from './spark.ts';

const T = (m: number) => new Date(Date.UTC(2026, 9, 20, 12, m)).toISOString();

/**
 * A series of one metric.
 *
 * @param label - Its legend words.
 * @param values - One value a minute from 12:00 UTC; `null` is a gap.
 * @returns The series.
 */
function series(label: string, values: (number | null)[]): Series {
	return {
		metric: label.startsWith('In') ? 'in_bps' : 'out_bps',
		label,
		collector_id: 'east',
		position: 'east',
		gaps: values.filter((v) => v === null).length,
		truncated: false,
		resolutions: [],
		markers: [],
		points: values.map((value, m) => ({ t: T(m), value, low: null, high: null, flags: [] }))
	};
}

/**
 * A traffic graph of core1 Gi0/0/3.
 *
 * @param inbound - Inbound values.
 * @param outbound - Outbound values.
 * @param minutes - The window's length.
 * @returns The graph.
 */
function graph(inbound: (number | null)[], outbound: (number | null)[], minutes = 1440): GraphView {
	return {
		kind: 'traffic',
		subject_id: 'i-1',
		subject: 'core1 Gi0/0/3',
		window: {
			start: T(0),
			end: new Date(Date.parse(T(0)) + minutes * 60000).toISOString(),
			preset: null,
			timezone: 'UTC',
			site_time_zone: null
		},
		source: 'auto',
		unit: { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 },
		series: [series('Inbound (east)', inbound), series('Outbound (east)', outbound)],
		references: [],
		truncated: false,
		available: true,
		reason: null,
		generated_at: T(0),
		notes: []
	};
}

describe('DASH-001: the words of a recent graph', () => {
	it('names the span, the last value of each series, and when', () => {
		expect(sparkText(graph([1e6, 2.5e6], [4e5, 3e5]))).toBe(
			'Traffic of core1 Gi0/0/3 over 24 h: last Inbound (east) 2.50 Mbit/s, ' +
				'Outbound (east) 0.300 Mbit/s at 2026-10-20 12:01 UTC'
		);
	});

	it('counts the points with no data, and keeps the last value before a gap (UI-010)', () => {
		const text = sparkText(graph([1e6, null, null], [2e6, 3e6, null]));
		expect(text).toContain(
			'last Inbound (east) 1.00 Mbit/s at 2026-10-20 12:00 UTC, ' +
				'Outbound (east) 3.00 Mbit/s at 2026-10-20 12:01 UTC;'
		);
		expect(text).toContain('3 of 6 points have no data');
		expect(text).not.toContain(' 0 ');
	});

	it('says "—" for a series with no value, never 0', () => {
		const empty = graph([null, null], [null, null]);
		expect(sparkText(empty)).toContain('last Inbound (east) —, Outbound (east) —;');
	});

	it('says what is shaded, the newest three, because the graph has no letters (E.59 #18)', () => {
		const view = graph([1e6, null, 1e6], [1e6, null, 1e6], 60);
		const band = (from: number, text: string) => ({
			kind: 'gap' as const,
			start: T(from),
			end: T(from + 5),
			text
		});
		const some = [band(1, 'no data'), band(10, 'the device restarted')];
		view.series.forEach((s) => (s.markers = some));
		expect(sparkText(view)).toMatch(
			/; shaded: 12:01 to 12:06 no data; 12:10 to 12:15 the device restarted$/
		);
		view.series.forEach((s) => (s.markers = [...some, band(20, 'a'), band(30, 'b')]));
		expect(sparkText(view)).toMatch(/; shaded: 12:10 to .* restarted; .* a; .* b; and 1 earlier$/);
		expect(sparkText(graph([1e6], [1e6]))).not.toContain('shaded');
	});

	it('gives the span in hours, or in minutes under an hour', () => {
		expect(spanText(graph([], [], 1440))).toBe('24 h');
		expect(spanText(graph([], [], 30))).toBe('30 min');
	});
});
