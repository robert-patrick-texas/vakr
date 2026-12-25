/**
 * The lists on a wall display (UI-013, E.59 #3, #13): nobody scrolls a wall, so no board scrolls
 * sideways at 1351 and 1265 px, with device names longer than it shows whole, old values, and ports
 * that are down, shut by a person, or unknown. The marks of use have their key there too. What a wall
 * leaves out stays on the pages (`list-values.spec.ts`).
 *
 * @packageDocumentation
 */
import { newDashboard } from './dashboards-support.ts';
import { newToken, setUp, shown } from './kiosk-support.ts';
import { LAPTOPS, sideways } from './laptop-support.ts';
import { seen } from './real-names.ts';
import { expect, settled, signIn, test } from './support.ts';
import { LONG, LONGER, WORDS, listWidgets, longNames } from './wide-rows.ts';

test('E.59 #13: no board of the wall scrolls sideways, whatever its ports do', async ({
	page,
	request
}) => {
	test.slow(); // five boards, two widths, three states of a port
	const made = await newDashboard(request, listWidgets());
	const { token } = await newToken(request);
	await setUp(page, token);
	const wide: string[] = [];
	for (const [window, word] of LAPTOPS.flatMap((w) => WORDS.map((s) => [w, s] as const))) {
		await page.setViewportSize(window);
		await longNames(page, word, LONGER);
		for (const board of ['overview', 'high-priority', 'wan', 'rankings', `dashboard/${made.id}`]) {
			await page.goto(`/kiosk/${board}`);
			await shown(page);
			if (board !== 'rankings')
				await expect(page.getByText(LONGER, { exact: true }).first()).toBeVisible();
			for (const line of await sideways(page))
				wide.push(`${board}, ${word}, at ${window.width}: ${line}`);
		}
	}
	// A name of 45 characters is whole on a wall, but for the domain that every name on it has.
	await longNames(page, 'Admin down', LONG);
	await page.goto('/kiosk/high-priority');
	await shown(page);
	const names = await seen(page.locator(`.cut[title="${LONG}"]`));
	expect(new Set(names)).toEqual(new Set([LONG.replace('.example.net', '')]));
	await request.delete(`/api/v1/dashboards/${made.id}`, { headers: made.csrf });
	expect(wide).toEqual([]);
});

test('E.59 #3: the key of the two marks stands under each list that shows one, and only there', async ({
	page,
	request,
	browser,
	baseURL
}) => {
	const made = await newDashboard(request, listWidgets().slice(0, 1));
	await signIn(page);
	const { token } = await newToken(request);
	const wall = await browser.newPage({ baseURL });
	await setUp(wall, token);
	// At every time of day the seed's circuits use at least 80% outbound, and its access ports never do.
	const key = /▲ 80% of the capacity or more\s*■ 95% or more/;
	for (const path of [
		'/',
		'/interfaces?view=two',
		'/interfaces?view=one',
		'/wan',
		`/dashboards/${made.id}`
	]) {
		await page.goto(path);
		await settled(page);
		await expect(page.getByTestId('marks-key').first(), path).toHaveText(key);
	}
	for (const board of ['overview', 'wan', `dashboard/${made.id}`]) {
		await wall.goto(`/kiosk/${board}`);
		await shown(wall);
		await expect(wall.getByTestId('marks-key').first(), board).toHaveText(key);
	}
	await page.goto('/interfaces?search=access2');
	await settled(page);
	await expect(page.locator('main table tbody tr')).toHaveCount(2);
	await expect(page.getByTestId('marks-key')).toHaveCount(0);
	await wall.close();
	await request.delete(`/api/v1/dashboards/${made.id}`, { headers: made.csrf });
});
