/**
 * What a plot of latency draws, where, and in which words (E.60 #3, E.63 #14 to #20; MPOS-008).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { DelayPosition, DelayRow } from '#lib/api/types.ts';
import { atPlaces, nameMarks } from './labels.ts';
import {
	SCATTER_MOST,
	byPlace,
	countWords,
	drawnRows,
	markState,
	msText,
	placed,
	viewWords,
	views
} from './marks.ts';
import { rankEnd, ranked, split } from './ranks.ts';
import { delayScale, placeLabels, polar } from './scale.ts';

const GREEN = {
	bucket: 'active',
	color: 'green',
	icon: '✔',
	label: 'OK',
	row: 1,
	severity: 0
} as const;
const RED = {
	bucket: 'attention',
	color: 'red',
	icon: '✖',
	label: 'Down',
	row: 2,
	severity: 0
} as const;
const AMBER = { ...RED, color: 'amber', icon: '▲', label: 'Packet loss' } as const;
const GRAY = { ...GREEN, bucket: 'offline', color: 'gray', label: 'Maintenance' } as const;

/**
 * What one collector sees of a device that is well.
 *
 * @param change - What is different.
 * @returns The view.
 */
function seen(change: Partial<DelayPosition> = {}): DelayPosition {
	return {
		collector_id: 'e', position: 'east', status: GREEN, reason: null, stands_out: false,
		measured_at: null, delay_ms: 20, loss_percent: 0, jitter_ms: 1, low_ms: 18, high_ms: 30,
		judged_delay_ms: 20, judged_jitter_ms: 1, usual_delay_ms: 20, usual_jitter_ms: 1,
		usual_reason: null, usual_computed_at: null, far: null, shaky: false, path: null, ...change
	}; // prettier-ignore
}

/**
 * A device.
 *
 * @param name - Its name, which is its ID too.
 * @param positions - What each collector sees.
 * @param place - Its site and region.
 * @returns The row.
 */
function device(name: string, positions = [seen()], place: Partial<DelayRow> = {}): DelayRow {
	return { device_id: name, name, positions, key_device: false, place: null,
		site: 'Mesa', site_id: 'mesa', region: 'West', ...place }; // prettier-ignore
}

const far = (times: number) => ({ direction: times > 1 ? 'slower' : 'faster', large: true, by_ms: 1, times }) as const; // prettier-ignore
const down = seen({ status: RED, stands_out: true, delay_ms: null, loss_percent: 100 });
const slow = seen({
	status: AMBER,
	stands_out: true,
	delay_ms: 90,
	judged_delay_ms: 80,
	far: far(4)
});

describe('where a mark stands (E.63 #15)', () => {
	it('puts 1 ms in the centre and the end of the scale at the edge', () => {
		const scale = delayScale([2, 280]);
		expect([scale.end, scale.share(0), scale.share(1), scale.share(300)]).toEqual([300, 0, 0, 1]);
		expect(scale.share(20)).toBeGreaterThan(scale.share(5));
	});
	it('goes on to 1,000 and 3,000 ms only when a delay needs it', () => {
		expect(delayScale([301]).end).toBe(1000);
		expect(delayScale([1200]).end).toBe(3000);
		expect(delayScale([1200]).lines).toContain(1000);
	});
	it('turns clockwise from the top', () => {
		expect(polar(100, 50, 0)).toEqual([100, 50]);
		const [x, y] = polar(100, 50, Math.PI / 2);
		expect([Math.round(x), Math.round(y)]).toEqual([150, 100]);
	});
	it('takes the median of three polls, and never a delay for a device that gives no answer', () => {
		expect(placed(slow)).toBe(80);
		expect(placed(seen({ judged_delay_ms: null }))).toBe(20);
		expect(placed({ delay_ms: null, judged_delay_ms: 80 })).toBeNull();
	});
	it('keeps a site at the same angle: by region, site and name, with no region last', () => {
		const rows = [
			device('z', undefined, { region: null, site: null }),
			device('b10'),
			device('b2'),
			device('a', undefined, { region: 'East', site: 'Oak' })
		];
		expect(byPlace(rows).map((r) => r.name)).toEqual(['a', 'b2', 'b10', 'z']);
		expect(atPlaces(rows, false).map(([key]) => key)).toHaveLength(1);
		expect(atPlaces(rows, true)).toHaveLength(4);
	});
});

describe('the shape of a mark (WEB-T09)', () => {
	it('tells the states apart, and never calls a missing reading an answer', () => {
		expect(markState(seen())).toBe('well');
		expect(markState(slow)).toBe('trouble');
		expect(markState(down)).toBe('none');
		expect(markState(seen({ status: GRAY }))).toBe('apart');
		const silent = seen({
			status: { ...AMBER, label: 'Unknown' },
			delay_ms: null,
			loss_percent: null
		});
		expect(markState(silent)).toBe('apart');
		expect(viewWords(silent)).toContain('from east no reading');
	});
	it('says what each collector sees, and joins none', () => {
		const row = device('a', [
			seen(),
			seen({ collector_id: 'w', position: 'west', delay_ms: 40, judged_delay_ms: 40 })
		]);
		expect(views(row, ['w', 'e']).map((p) => p.position)).toEqual(['west', 'east']);
		expect(views(row, ['w']).map(viewWords)).toEqual([
			'from west 40.0 ms, usual 20.0 ms, jitter 1.0 ms, loss 0%'
		]);
		expect(viewWords(down)).toContain('no answer');
		expect([msText(null), msText(172.4), msText(1.25)]).toEqual(['—', '172 ms', '1.3 ms']);
	});
});

describe('what a scatter plot draws (E.63 #16)', () => {
	const lossy = seen({ status: AMBER, stands_out: true, loss_percent: 40 });
	const rows = [
		device('well'),
		device('slow', [slow]),
		device('lossy', [lossy]),
		device('down', [down])
	];
	it('draws what stands out alone, the worst first', () => {
		expect(drawnRows(rows, ['e'], false, false).map((r) => r.name)).toEqual([
			'down',
			'lossy',
			'slow'
		]);
	});
	it('leaves a loss out of the plot against usual', () => {
		expect(drawnRows(rows, ['e'], true, false).map((r) => r.name)).toEqual(['down', 'slow']);
	});
	it('adds the normal ones when asked, and never more than its most', () => {
		expect(drawnRows(rows, ['e'], false, true)).toHaveLength(4);
		const many = Array.from({ length: 90 }, (_, n) => device(`d${n}`, [slow]));
		expect(drawnRows(many, ['e'], false, true)).toHaveLength(SCATTER_MOST);
	});
	it('says in numbers what stands out, what has no reading, and what has no usual figure', () => {
		const none = {
			devices: 9,
			stands_out: 0,
			no_answer: 0,
			loss: 0,
			far: 0,
			shaky: 0,
			no_reading: 0,
			usual_unknown: 0
		};
		expect(countWords(none)).toBe('None stands out.');
		expect(countWords({ ...none, no_answer: 1, far: 4, no_reading: 2, usual_unknown: 1 })).toBe(
			'1 gives no answer, 4 are far from their usual delay. 2 have no reading. 1 has no usual figure yet.'
		);
	});
});

describe('rankings (E.63 #18)', () => {
	it('puts the highest delay first, and takes out what has no delay at all', () => {
		const rows = [device('low'), device('gone', [down]), device('high', [slow])];
		const { ranked: list, silent } = split(ranked(rows, ['e'], false));
		expect(list.map((r) => [r.name, r.text])).toEqual([
			['high', '80.0 ms ▲'],
			['low', '20.0 ms']
		]);
		expect(silent.map((r) => r.name)).toEqual(['gone']);
	});
	it('names the site where one device stands for it, and ends the scale on a round number', () => {
		const ranks = ranked([device('a')], ['e'], true);
		expect(ranks[0]?.name).toBe('Mesa');
		expect(rankEnd(ranks)).toBe(30);
		expect(rankEnd([])).toBe(1);
	});
});

describe('names beside marks', () => {
	const label = (key: string, x: number, y: number) => ({
		key,
		x,
		y,
		text: 'core-rtr-01',
		anchor: 'start' as const
	});
	it('leaves out a name that would cover one before it, or leave the drawing', () => {
		const labels = [
			label('a', 10, 50),
			label('b', 20, 55),
			label('c', 10, 90),
			label('d', 280, 50)
		];
		expect(placeLabels(labels, 300).map((l) => l.key)).toEqual(['a', 'c']);
	});
	it('puts a name at the other side of its mark, where it would cover another mark', () => {
		const marks = [
			{ row: device('a'), x: 200, y: 100, named: true },
			{ row: device('b'), x: 220, y: 100, named: false }
		];
		const put = () => nameMarks(marks, 600, 11);
		expect(put()).toMatchObject([{ key: 'a', x: 189, y: 104, anchor: 'end' }]);
		// With a mark at that side too, it stands over its own.
		marks.push({ row: device('c'), x: 180, y: 100, named: false });
		expect(put()).toMatchObject([{ key: 'a', x: 200, y: 90, anchor: 'middle' }]);
	});
	it('has one name for marks that cover each other, and says how many more there are', () => {
		const marks = ['a', 'b', 'c'].map((n) => ({ row: device(n), x: 100, y: 100, named: true }));
		expect(nameMarks(marks, 600, 11).map((l) => l.text)).toEqual(['a and 2 more']);
	});
});
