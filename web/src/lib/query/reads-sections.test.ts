/**
 * The graphs of several interfaces: one request on one time grid, and one interface at a time where the
 * routes for several end (Appendix E.60 #10, #11; DASH-001).
 *
 * @packageDocumentation
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '#lib/api/client.ts';
import { graphsQuery, perRequest, portQuery } from './reads-sections.ts';

const DAY = { start: '2026-12-23T10:00:00Z', end: '2026-12-24T10:00:00Z' };
const MONTH = { ...DAY, start: '2026-11-24T10:00:00Z' };
const signal = new AbortController().signal;

/**
 * Answer every request with one graph of each interface, and note what was asked.
 *
 * @returns The calls, as they come.
 */
function answering() {
	const graph = { subject_id: 'a' };
	const data = { ...graph, graphs: [graph], missing: [] };
	const get = vi.spyOn(api, 'GET');
	get.mockResolvedValue({ data, response: new Response() } as never);
	return get.mock.calls as unknown as [path: string, options: object][];
}

afterEach(() => vi.restoreAllMocks());

describe('the graphs of several interfaces', () => {
	it('come in one request for each kind, on the grid of the pings', async () => {
		const asked = answering();
		await graphsQuery('traffic', ['a', 'b'], DAY, 150, 'east').queryFn({ signal });
		await graphsQuery('packets', ['a', 'b'], DAY, 150, 'east').queryFn({ signal });
		await graphsQuery('errors', ['a', 'b'], DAY, 150, null).queryFn({ signal });
		expect(asked.map(([path]) => path)).toEqual(
			['traffic', 'packets', 'errors'].map((kind) => `/api/v1/interfaces/history/${kind}`)
		);
		const query = { ...DAY, max_points: 150, interface: ['a', 'b'], grid: true };
		expect(asked[1]?.[1]).toMatchObject({
			params: { query: { ...query, collector: 'east' } }
		});
	});
	it('are read one by one in a window of more than 7 days', async () => {
		const asked = answering();
		expect([perRequest(DAY), perRequest(MONTH)]).toEqual([6, 1]);
		const views = await graphsQuery('errors', ['a'], MONTH, 150, 'east').queryFn({ signal });
		expect(views.map((v) => v.subject_id)).toEqual(['a']);
		const [path, options] = asked[0] ?? [];
		expect(path).toBe('/api/v1/interfaces/{interface_uuid}/history/errors');
		expect(options).toMatchObject({ params: { path: { interface_uuid: 'a' } } });
	});
	it('never share an answer between kinds, or with the graph of one interface', () => {
		const keys = [
			graphsQuery('traffic', ['a'], DAY, 150, null),
			graphsQuery('packets', ['a'], DAY, 150, null),
			graphsQuery('errors', ['a'], DAY, 150, null),
			portQuery('errors', 'a', DAY, 150, null)
		].map(({ queryKey }) => JSON.stringify(queryKey));
		expect(new Set(keys).size).toBe(4);
	});
});
