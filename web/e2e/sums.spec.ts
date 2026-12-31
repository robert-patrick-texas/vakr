/**
 * A sum goes on without a circuit that is down, and says so (RATE-004, SNMP-006, UI-010, UI-011, UI-015; Appendix
 * E.78): the hatch, the key, the slider, and the line with the reason.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import type { GraphView, TimelineView } from '../src/lib/api/types.ts';
import { makePage, section, sectionOf, watchGraphs } from './pages-support.ts';
import { expect, rewrite, settled, test } from './support.ts';

const MINUTE = 60_000;
const PORTS = ['core1/Gi0/0/1', 'core1/Gi0/0/2', 'hou-rtr-02/Gi0/0/0'];

/** The line above the graphs, while the second circuit was down. */
const LINE =
	/^Hatched: not all were measured, so the sum is at least this much\. \S.* was down (\d\d-\d\d )?\d\d:\d\d to (\d\d-\d\d )?\d\d:\d\d\.$/;

/**
 * Let a circuit be down from 40 to 20 minutes before the end of the window.
 *
 * The state is as the API has it for such a port: it has no sample, and the status records give the reason
 * (`tests/unit/query/test_history_outage.py`).
 *
 * @param page - The page.
 * @param down - The interface.
 */
async function takeDown(page: Page, down: string | undefined): Promise<void> {
	const away = (end: string) => [40, 20].map((m) => Date.parse(end) - m * MINUTE) as [number, number]; // prettier-ignore
	await rewrite(page, /\/interfaces\/history\/traffic$/, (json: { graphs: GraphView[] }) => {
		for (const { series, window, subject_id: id } of json.graphs) {
			const [from, to] = away(window.end);
			for (const p of id === down ? series.flatMap((s) => s.points) : [])
				if (Date.parse(p.t) >= from && Date.parse(p.t) < to) p.value = null;
		}
	});
	await rewrite(page, /\/history\/status$/, (json: TimelineView) => {
		const [from, to] = away(json.window.end).map((t) => new Date(t).toISOString());
		const { start, end } = json.window;
		json.segments = [[start, from, 'up'], [from, to, 'down'], [to, end, 'up']].map(([a = '', b = '', oper = '']) => ({ start: a, end: b, admin: 'up', oper, samples: oper === 'up' ? 20 : 0 })); // prettier-ignore
	});
}

test('RATE-004, E.78: a circuit that is down leaves the sum "at least", with the reason and the time', async ({
	page,
	campus
}) => {
	const ids = PORTS.map((p) => campus.fixtures.interfaces[p] ?? '');
	const [, down] = ids;
	await takeDown(page, down);
	const made = await makePage(page, campus.url, [
		section('bands', 'Bands', { look: 'inbound', interfaces: ids })
	]);
	const { asked } = watchGraphs(page);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const bands = sectionOf(page, 'Bands');
	await expect(bands.getByTestId('whose-gaps')).toHaveText(LINE);
	// The states of the one that is missing, and of no other.
	const states = asked.filter((a) => a.includes('/history/status'));
	expect(states.map((a) => a.includes(String(down)))).toEqual([true]);

	const said = bands.locator('.u-legend .u-series').filter({ hasText: 'Together' });
	await expect(said).toContainText(/Together\s*[\d.]+ [GMk]?bit\/s$/);
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await slider.focus();
	for (let n = 0; n < 30; n += 1) await page.keyboard.press('ArrowLeft');
	await expect(slider).toHaveAttribute(
		'aria-valuetext',
		/ —, .*together at least [\d.]+ [GMk]?bit\/s \(2 of 3\)/
	);
	await expect(said).toContainText(/at least [\d.]+ [GMk]?bit\/s \(2 of 3\)$/);
	// The dot of the missing circuit is away: its place would be on the line of the circuit below it.
	const dots = bands.locator('.u-cursor-pt');
	await expect(dots).toHaveCount(4);
	expect(await dots.evaluateAll((all) => all.map((d) => d.clientWidth > 0))).toEqual([true, false, true, true]); // prettier-ignore
});

test('UI-013, E.78 #3: the reason stays in a refresh, until the next answer is there', async ({
	page,
	campus
}) => {
	const ids = PORTS.map((p) => campus.fixtures.interfaces[p] ?? '');
	await takeDown(page, ids[1]);
	let views = 0;
	await rewrite(page, /\/view$/, (json: { generated_at: string }) => {
		// From 10 minutes ago, so that the window never leaves the samples of the seed.
		const moved = (2 * views - 10) * MINUTE;
		json.generated_at = new Date(Date.parse(json.generated_at) + moved).toISOString();
		views += 1;
	});
	let held = false;
	const waiting: string[] = [];
	await page.route(/\/history\/status/, async (route) => {
		if (held) waiting.push(route.request().url());
		while (held) await new Promise((done) => setTimeout(done, 50));
		await route.fallback().catch(() => undefined);
	});
	const bands = section('bands', 'Bands', { look: 'inbound', interfaces: ids });
	const made = await makePage(page, campus.url, [bands], { refresh_s: 15 });
	await page.clock.install();
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const line = sectionOf(page, 'Bands').getByTestId('whose-gaps');
	await expect(line).toHaveText(LINE);
	await settled(page);
	held = true;
	await page.clock.runFor('00:16');
	await expect.poll(() => waiting.length).toBeGreaterThan(0);
	await expect(line).toHaveText(LINE);
	held = false;
	await settled(page);
	await expect(line).toHaveText(LINE);
});
