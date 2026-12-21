/**
 * A list's recent graphs come a group of rows at a time, only once a row of the group is on
 * screen, and each row says what it shows (DASH-001, Appendix E.52, UI-014, UI-015).
 *
 * @packageDocumentation
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { ApiFailure } from '#lib/api/errors.ts';
import type { GraphBatchView, GraphView } from '#lib/api/types.ts';
import { groupsOf, rowGraph } from './recent-graphs.svelte.ts';
import { GRAPHS_PER_REQUEST } from './reads-history.ts';

/**
 * A traffic graph of interface `b`.
 *
 * @param values - Its inbound values; `null` is a gap.
 * @param reason - Why it is not available, if it is not.
 * @returns The graph, as far as a row reads it.
 */
function graph(values: (number | null)[], reason: string | null = null): GraphView {
	const points = values.map((value) => ({
		t: '2026-10-20T12:00:00Z',
		value,
		low: null,
		high: null,
		flags: []
	}));
	const series = { metric: 'in_bps', label: 'Inbound', collector_id: 'east', position: 'east' };
	const parts = { gaps: 0, truncated: false, resolutions: [], markers: [], points };
	return {
		subject_id: 'b',
		available: reason === null,
		reason,
		series: [{ ...series, ...parts }]
	} as unknown as GraphView;
}

const VIEW = graph([null, 1e6]);
const ANSWER: GraphBatchView = { graphs: [VIEW], missing: ['c'] };
const DOWN = new ApiFailure('unavailable', 503, { message: 'vakr-api is starting' });

describe('E.52: groups of rows', () => {
	it('cuts a page into groups of at most GRAPHS_PER_REQUEST, in order', () => {
		const ids = Array.from({ length: 25 }, (_, i) => `i${i}`);
		const groups = groupsOf(ids);
		expect(groups.map((g) => g.length)).toEqual([12, 12, 1]);
		expect(groups.flat()).toEqual(ids);
		expect(groupsOf([])).toEqual([]);
	});
});

describe("E.52: the group size is the API's", () => {
	it("equals the route's largest number of interfaces, so no group is refused", () => {
		const api = JSON.parse(
			readFileSync(new URL('../../../../docs/api/openapi.json', import.meta.url), 'utf8')
		);
		const route = api.paths['/api/v1/interfaces/history/traffic'].get;
		const asked = route.parameters.find((p: { name: string }) => p.name === 'interface');
		expect(GRAPHS_PER_REQUEST).toBe(asked.schema.maxItems);
	});
});

describe('DASH-001: what a row shows', () => {
	it('waits until a row of its group is on screen', () => {
		expect(rowGraph('b', false, { data: ANSWER, error: null })).toEqual({ kind: 'deferred' });
		expect(rowGraph('b', true, undefined)).toEqual({ kind: 'loading' });
		expect(rowGraph('b', true, { data: undefined, error: null })).toEqual({ kind: 'loading' });
	});

	it('shows its graph, and names an interface the answer did not find', () => {
		expect(rowGraph('b', true, { data: ANSWER, error: null })).toEqual({
			kind: 'ready',
			view: VIEW,
			stale: false
		});
		expect(rowGraph('c', true, { data: ANSWER, error: null })).toEqual({ kind: 'missing' });
	});

	it('says why a graph has nothing to draw: no telemetry, or every point a gap, never 0', () => {
		const answer = (view: GraphView) => ({ data: { graphs: [view], missing: [] }, error: null });
		expect(rowGraph('b', true, answer(graph([null, null])))).toEqual({ kind: 'empty' });
		expect(rowGraph('b', true, answer(graph([], 'telemetry unavailable: x')))).toEqual({
			kind: 'unavailable',
			text: 'telemetry unavailable: x'
		});
	});

	it('names a failed load, and keeps a graph whose refresh failed as stale (UI-015)', () => {
		expect(rowGraph('b', true, { data: undefined, error: DOWN })).toEqual({
			kind: 'failed',
			text: 'Backend unavailable'
		});
		expect(rowGraph('b', true, { data: ANSWER, error: DOWN })).toMatchObject({
			kind: 'ready',
			stale: true
		});
	});
});
