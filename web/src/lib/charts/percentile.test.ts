/**
 * The 95th percentile in words, and when it shows (E.72; RATE-008, MPOS-008, UI-010, invariant 1).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphView } from '#lib/api/types.ts';
import { isPercentile, measuredText, percentileText, showsPercentile } from './percentile.ts';
import { useGraph } from './use-graph.ts';

/** The figure of one series: value, measured quarter-hours, all of them, and why there is none. */
type Figure = [value: number | null, measured: number, all: number, reason?: string];

/**
 * Build a traffic answer.
 *
 * @param figures - By metric and position, such as `out_bps east`.
 * @returns The answer, in Mbit/s.
 */
function traffic(figures: Record<string, Figure | null>): GraphView {
	return {
		...{ available: true, kind: 'traffic' },
		unit: { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 },
		references: [{ kind: 'capacity', value: 1e9, label: 'Capacity 1 Gbit/s' }],
		series: Object.entries(figures).map(([name, figure]) => {
			const [metric, position] = name.split(' ');
			const [value = null, measured, quarter_hours, reason = null] = figure ?? [];
			const p95 = figure && { value, measured, quarter_hours, reason };
			return { metric, position, points: [], p95 };
		})
	} as unknown as GraphView;
}

const DAY = 86_400_000;
const days = (n: number) => ({
	start: new Date(0).toISOString(),
	end: new Date(n * DAY).toISOString()
});

describe('E.72: when the 95th percentile shows', () => {
	it('shows from 10 days on, until a person chooses', () => {
		expect([7, 9.99, 10, 400].map((n) => showsPercentile('auto', days(n)))).toEqual([
			false,
			false,
			true,
			true
		]);
		expect([showsPercentile('on', days(1)), showsPercentile('off', days(400))]).toEqual([
			true,
			false
		]);
	});

	it('is told from a capacity by its kind', () => {
		const kinds = ['p95_in', 'p95_out', 'capacity', 'capacity_in', 'capacity_out'];
		expect(kinds.map(isPercentile)).toEqual([true, true, false, false, false]);
	});
});

describe('E.72: the figures in words', () => {
	it('name both directions, what they rest on, and how much was measured', () => {
		const view = traffic({ 'in_bps east': [398e6, 98, 100], 'out_bps east': [412.4e6, 98, 100] });
		expect(percentileText(view)).toBe(
			'in 398 Mbit/s, out 412 Mbit/s (15-minute averages, 98% measured)'
		);
	});

	it('give each direction its own share where they differ, and why one has none', () => {
		const view = traffic({ 'in_bps east': [4e6, 100, 100], 'out_bps east': [null, 3, 100, 'few'] });
		expect(percentileText(view)).toBe(
			'in 4.00 Mbit/s (100% measured), out none (3% measured) (15-minute averages). None: few'
		);
	});

	it('name each collector, and never one figure for two', () => {
		const view = traffic({ 'in_bps east': [1e6, 50, 50], 'in_bps west': [2e6, 50, 50] });
		expect(percentileText(view)).toBe(
			'in from east 1.00 Mbit/s, in from west 2.00 Mbit/s (15-minute averages, 100% measured)'
		);
	});

	it('say why there is none, and nothing for a graph that has no such figure', () => {
		const none = traffic({
			'in_bps east': [null, 0, 9, 'why'],
			'out_bps east': [null, 0, 9, 'why']
		});
		expect(percentileText(none)).toBe('none: why');
		expect(percentileText(traffic({ 'in_bps east': null }))).toBeNull();
	});

	it('never round a share up to all of the window, or down to nothing', () => {
		const share = (measured: number, all: number) =>
			measuredText(traffic({ 'in_bps east': [1, measured, all] }).series[0] as never);
		expect([share(38399, 38400), share(1, 38400), share(0, 96), share(96, 96)]).toEqual([
			'99% measured',
			'under 1% measured',
			'not measured',
			'100% measured'
		]);
	});
});

describe('E.72, E.63 #22: the use worked out from a traffic answer', () => {
	it('has the figure in percent, and takes no 95th percentile for a capacity', () => {
		const view = traffic({ 'in_bps east': [4e8, 96, 96] });
		view.references.unshift({ kind: 'p95_in', value: 4e8, label: '95th percentile in' });
		const use = useGraph(view);
		expect(use.series[0]?.p95?.value).toBe(40);
		expect(use.references.map((r) => r.kind)).toEqual(['capacity']);
	});
});
