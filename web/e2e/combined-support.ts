/**
 * Four internet circuits whose traffic a test knows, for the tests of combined interfaces (UI-004, RATE-004;
 * Appendix E.80).
 *
 * The seed's own circuits, with the values of the answers changed on their way: circuit n carries n times 100
 * Mbit/s in and n times 10 out, of a capacity of 1 Gbit/s. One of them can be down for the last
 * 50 minutes, as the API has a port that is down: no value, and the marker of a gap.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { makePage, section, type Body, type MadePage } from './pages-support.ts';
import type { Server } from './servers.ts';
import { rewrite } from './support.ts';

/** The four circuits, in the order of the sum. */
export const CIRCUITS = [
	'hou-rtr-01/Gi0/0/0',
	'hou-rtr-02/Gi0/0/0',
	'core1/Gi0/0/1',
	'core1/Gi0/0/2'
];
const MBPS = 1e6;
/** What circuit 1 has of each metric; circuit n has n times as much. */
const VALUES: Record<string, number> = {
	in_bps: 100 * MBPS, out_bps: 10 * MBPS, in_pps: 1000, out_pps: 500,
	in_errors: 0.1, out_errors: 0, in_discards: 0, out_discards: 2
}; // prettier-ignore
const DOWN_MS = 50 * 60_000;

/** The parts of a graph answer that these tests change. */
interface Graph {
	subject_id: string;
	generated_at: string;
	window: { end: string };
	unit: { base: string; display: string; divisor: number };
	references: { kind: string; value: number; label: string }[];
	series: {
		metric: string;
		points: { t: string; value: number | null; low?: number | null; high?: number | null }[];
		markers: { kind: string; start: string; end: string; text: string }[];
		partial_steps: unknown;
	}[];
}

/** What a test says of the circuits. */
export interface Known {
	/** The place of the circuit that is down, from 0; null for none. */
	down: number | null;
	/** The place of the circuit whose packets nobody counts. */
	uncounted?: number;
	/** The place of the circuit whose device counts no drops inbound, and does outbound. */
	oneWay?: number;
	/** When each graph was made, for a test of its age; else the server's own time. */
	made?: string;
}

/**
 * Give the circuits values that a test knows.
 *
 * @param page - The page, before it asks.
 * @param campus - The server.
 * @param known - Which circuit is down; the test may change it before the next request.
 */
export async function knownTraffic(page: Page, campus: Server, known: Known): Promise<void> {
	const ids = CIRCUITS.map((name) => campus.fixtures.interfaces[name]);
	const change = (graph: Graph) => {
		const n = ids.indexOf(graph.subject_id);
		if (n < 0) return;
		graph.generated_at = known.made ?? graph.generated_at;
		const never = n === known.uncounted && graph.unit.base === 'pkt/s';
		const from = new Date(Date.parse(graph.window.end) - DOWN_MS).toISOString();
		if (graph.unit.base === 'bit/s')
			graph.references = [{ kind: 'capacity', value: 1000 * MBPS, label: 'Capacity: 1 Gb/s' }];
		for (const s of graph.series) {
			// A collector that reads no traffic goes on reading none.
			if (s.points.every((p) => p.value === null)) continue;
			const none = never || (n === known.oneWay && s.metric === 'in_discards');
			const value = none ? null : (VALUES[s.metric] ?? 0) * (n + 1);
			const away = (t: string) => n === known.down && Date.parse(t) >= Date.parse(from);
			s.points = s.points.map((p) => {
				const now = away(p.t) ? null : value;
				return { ...p, value: now, low: now, high: now };
			});
			// The seed has stretches without samples: with these values no step is measured in part.
			s.partial_steps = null;
			s.markers =
				n === known.down
					? [{ kind: 'gap', start: from, end: graph.window.end, text: 'no data' }]
					: [];
		}
	};
	await rewrite(page, /\/interfaces\/history\/(traffic|packets|errors)$/, (json: { graphs: Graph[] }) =>
		json.graphs.forEach(change)
	); // prettier-ignore
}

/**
 * Hold answers back while a test looks at a page that waits for them.
 *
 * @param page - The page, before it asks.
 * @param path - Which requests.
 * @returns Set `on` to hold them; false lets them go on.
 */
export async function holding(page: Page, path: RegExp): Promise<{ on: boolean }> {
	const hold = { on: false };
	await page.route(path, async (route) => {
		while (hold.on) await new Promise((done) => setTimeout(done, 50));
		await route.fallback().catch(() => undefined);
	});
	return hold;
}

/**
 * Make a page with the four circuits together.
 *
 * @param page - The browser's page.
 * @param campus - The server.
 * @param more - Other choices of the section.
 * @returns The page.
 */
export function combinedPage(page: Page, campus: Server, more: Body = {}): Promise<MadePage> {
	const interfaces = CIRCUITS.map((name) => campus.fixtures.interfaces[name]);
	return makePage(page, campus.url, [
		section('combined', 'Internet', { look: 'all', height: 'low', interfaces, ...more })
	]);
}
