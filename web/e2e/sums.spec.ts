/**
 * A sum goes on without a circuit that is down, and says so (RATE-004, SNMP-006, UI-010, UI-011, UI-015; Appendix
 * E.78): the hatch, the key, the slider, and the line with the reason.
 *
 * @packageDocumentation
 */
import type { GraphView, TimelineView } from '../src/lib/api/types.ts';
import { makePage, section, sectionOf, watchGraphs } from './pages-support.ts';
import { expect, rewrite, test } from './support.ts';

const MINUTE = 60_000;
const PORTS = ['core1/Gi0/0/1', 'core1/Gi0/0/2', 'hou-rtr-02/Gi0/0/0'];

test('RATE-004, E.78: a circuit that is down leaves the sum "at least", with the reason and the time', async ({
	page,
	campus
}) => {
	const ids = PORTS.map((p) => campus.fixtures.interfaces[p] ?? '');
	const [, down] = ids;
	// From 40 to 20 minutes before the end of the window the second circuit is down.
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
		json.segments = [[start, from, 'up'], [from, to, 'down'], [to, end, 'up']].map(([a = '', b = '', oper = '']) => ({ start: a, end: b, admin: 'up', oper, samples: 9 })); // prettier-ignore
	});
	const made = await makePage(page, campus.url, [
		section('bands', 'Bands', { look: 'inbound', interfaces: ids })
	]);
	const { asked } = watchGraphs(page);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const bands = sectionOf(page, 'Bands');
	await expect(bands.getByTestId('whose-gaps')).toHaveText(
		/^Hatched: not all were measured, so the sum is at least this much\. \S.* was down (\d\d-\d\d )?\d\d:\d\d to (\d\d-\d\d )?\d\d:\d\d\.$/
	);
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
