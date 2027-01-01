/**
 * The words of a plot claim no more than is known, and the names go to what a person looks for (E.63
 * #14 to #16, #28; UI-014, invariant 1).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { DelayCounts } from '#lib/api/types.ts';
import { drawnRows, hasPlace, namedRows, spreadWords, viewWords } from './marks.ts';
import { ranked, rankEnd } from './ranks.ts';
import { fit } from './letters.ts';
import { plotName } from './plot-names.svelte.ts';
import { placeLabels } from './scale.ts';
import { AMBER, device, down, GRAY, seen, slow } from './testkit.ts';
import { countsFor, countWords, noneWords, restWords, type Scatter } from './words.ts';

const USUAL: DelayCounts = { devices: 9, stands_out: 0, no_answer: 0, loss: 0, far: 0, shaky: 0,
	no_reading: 0, usual_unknown: 0, as_usual: 9, quiet: 0 }; // prettier-ignore
const scatter = (change: Partial<Scatter> = {}): Scatter => ({ look: 'delay_loss', counts: USUAL,
	rows: [], drawn: 0, who: ['e'], sites: false, normal: false, ...change }); // prettier-ignore
/** Nothing was read of it. */
const blind = seen({ status: { ...AMBER, label: 'Unknown' }, delay_ms: null, loss_percent: null });
/** It answers, and nobody knows yet what is usual for it. */
const young = seen({ usual_delay_ms: null, judged_delay_ms: null });

describe('the counts in words (E.63 #16)', () => {
	it('says that nothing stands out only where every device was compared', () => {
		expect(countWords(USUAL)).toBe('None stands out.');
		const some = { ...USUAL, as_usual: 5, no_answer: 1, far: 4, no_reading: 2, usual_unknown: 1 };
		expect(countWords(some)).toBe(
			'1 gives no answer, 4 are far from their usual delay. 2 have no reading. 1 has no usual figure yet.'
		);
		expect(countWords({ ...USUAL, as_usual: 0, no_reading: 9 })).toBe('9 have no reading.');
		expect(countWords({ ...USUAL, as_usual: 8, quiet: 1 })).toBe(
			'1 is in maintenance or disabled.'
		);
	});
	it('says so of an empty plot too, and never while something is not known', () => {
		expect(noneWords(scatter())).toBe('No device stands out.');
		expect(noneWords(scatter({ look: 'usual' }))).toBe('No device is far from its usual delay.');
		for (const change of [
			{ no_answer: 9 },
			{ no_reading: 1 },
			{ usual_unknown: 1 },
			{ quiet: 1 }
		]) {
			const counts = { ...USUAL, as_usual: 8, ...change };
			for (const look of ['usual', 'delay_loss'])
				expect(noneWords(scatter({ look, counts }))).toBe('Nothing to draw.');
		}
		expect(noneWords(scatter({ counts: null }))).toBe('Nothing to draw.');
		// The collector is Off for every device (E.86 #1).
		const none = scatter({ look: 'usual', counts: { ...USUAL, devices: 0, as_usual: 0 } });
		expect(noneWords(none)).toBe('Nothing to draw.');
	});
	it('says that the devices that stand for the sites are usual, and not that all are', () => {
		const counts = { ...USUAL, as_usual: 5, no_answer: 4 };
		const words = noneWords(scatter({ counts, sites: true, rows: [device('lead')] }));
		expect(words).toBe(
			'The devices that stand for the sites are within their usual. The others are not drawn.'
		);
		const unknown = scatter({ counts, sites: true, rows: [device('lead', [young])] });
		expect(noneWords(unknown)).toBe('Nothing to draw.');
	});
	it('counts as usual only what was compared', () => {
		const counts = { ...USUAL, as_usual: 0, usual_unknown: 9 };
		expect(restWords(scatter({ counts }))).toBe('');
		expect(restWords(scatter())).toBe('9 devices are within their usual and not drawn.');
	});
});

describe('the counts of the collectors that are drawn (E.63 #14)', () => {
	it('takes those of the one collector, or of all together', () => {
		const west = { ...USUAL, as_usual: 8, no_answer: 1 };
		const both = { ...USUAL, as_usual: 0, no_answer: 9 };
		const selection = {
			latency: both,
			latency_each: [
				{ collector_id: null, counts: both },
				{ collector_id: 'w', counts: west }
			]
		};
		expect(countsFor(selection, ['w'])).toBe(west);
		expect(countsFor(selection, ['e', 'w'])).toBe(both);
		expect(countsFor({ latency: west, latency_each: [] }, ['w'])).toBe(west);
	});
});

describe('what has a place on a scatter plot (E.63 #16, invariant 1)', () => {
	it('draws no reading and no comparison at the foot, where they would read as usual', () => {
		const places = [seen(), down, slow, blind, young, seen({ status: GRAY })];
		expect(places.map((p) => hasPlace(p, false))).toEqual([true, true, true, false, false, true]);
		expect(hasPlace({ ...young, loss_percent: 20 }, false)).toBe(true); // its loss has a place
		expect(hasPlace({ ...young, loss_percent: 20 }, true)).toBe(false);
		const rows = [device('well'), device('blind', [blind]), device('young', [young])];
		expect(drawnRows(rows, ['e'], false, true).map((r) => r.name)).toEqual(['well']);
	});
});

describe('names go to the devices that moved (E.63 #15)', () => {
	it('gives those that are down at most three names while others stand out', () => {
		const dead = Array.from({ length: 12 }, (_, n) => device(`down${n}`, [down]));
		const moved = device('moved', [slow]);
		const names = namedRows([...dead, device('well'), moved], ['e'], 7).map((r) => r.name);
		expect(names[0]).toBe('moved');
		expect(names).toHaveLength(7);
		expect(names).not.toContain('well');
		const many = Array.from({ length: 9 }, (_, n) => device(`far${n}`, [slow]));
		const mixed = namedRows([...dead, ...many], ['e'], 7).map((r) => r.name.slice(0, 3));
		expect(mixed).toEqual(['far', 'far', 'far', 'far', 'dow', 'dow', 'dow']);
	});
	it('measures a name, and does not guess it from its letters (E.63 #15)', () => {
		const wide = (text: string, bold = true) => [...text].length * (bold ? 11 : 10);
		const label = { key: 'f', x: 380, y: 200, text: 'Frankfurt', anchor: 'start' as const, at: 370 }; // prettier-ignore
		expect(placeLabels([label], 460)[0]?.anchor).toBe('start');
		expect(placeLabels([label], 460, [], [], wide)[0]?.anchor).toBe('end'); // 99 px have no room there
		expect(placeLabels([{ ...label, quiet: true }], 471, [], [], wide)[0]?.anchor).toBe('start');
		expect(fit('mesa-rtr-01', 90, true, wide)).toBe('mesa-rt…');
		expect(fit('mesa', 44, true, wide)).toBe('mesa');
	});
	it('writes a name without its domain, and never cuts what tells two of them apart (E.62 #14)', () => {
		const wide = (text: string) => [...text].length * 10;
		const name = 'hou-dc1-distribution-sw-01.net.example.com';
		expect(plotName(name)).toBe('hou-dc1-distribution-sw-01');
		const short = plotName(name, 180, true, 'device', wide);
		expect(short).toMatch(/^hou-dc1.*….*sw-01$/);
		expect(wide(short)).toBeLessThanOrEqual(180);
	});
	it('keeps a name at the edge inside the drawing', () => {
		const label = { key: 'f', x: 460, y: 200, text: 'Frankfurt 1/12', anchor: 'start' as const, at: 450 }; // prettier-ignore
		const beside = [[430, 200]] as const;
		const [put] = placeLabels([label], 480, beside);
		expect(put).toMatchObject({ anchor: 'middle', y: 186 });
		expect((put?.x ?? 0) + (14 * 6.6) / 2).toBeLessThanOrEqual(480);
		const region = { key: 'r', x: 440, y: 186, text: 'Europe', anchor: 'middle' as const };
		expect(placeLabels([label], 480, beside, [region])[0]?.y).toBe(200); // not over the region
	});
});

describe('a wide spread has a sign and words of its own (E.63 #28)', () => {
	const spread = { far_steps: 4, steps: 20, shaky: false, low_ms: 33, high_ms: 1400 };
	it('stands beside the sign for far, and holds its place on the scale', () => {
		const rows = [device('calm'), device('wide', [seen({ spread })]), device('both', [{ ...slow, spread }])]; // prettier-ignore
		const list = ranked(rows, ['e'], false);
		expect(list.map((r) => [r.name, r.far, r.wide, r.text])).toEqual([
			['both', true, true, '80.0 ms ▲ ↕'],
			['calm', false, false, '20.0 ms'],
			['wide', false, true, '20.0 ms ↕']
		]);
		expect(rankEnd(list)).toBe(1500);
	});
	it('says the range, the steps and the jitter', () => {
		expect(spreadWords(spread)).toBe(
			'wide spread in 5 hours: 33.0 ms to 1400 ms, 4 of 20 steps far from usual'
		);
		const shaky = { far_steps: 0, steps: 0, shaky: true, low_ms: null, high_ms: null };
		expect(spreadWords(shaky)).toBe('wide spread in 5 hours, much more jitter than usual');
		expect(viewWords(seen({ spread }))).toContain('wide spread in 5 hours');
		expect(viewWords(seen())).not.toContain('spread');
	});
});
