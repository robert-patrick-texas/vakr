/**
 * A save that meets a background read, and a form that is behind the page (DB-003, META-009).
 *
 * @packageDocumentation
 */
import type { Page, Route } from '@playwright/test';
import { change, comeBack, make } from './edit-support.ts';
import { adminCsrf } from './kiosk-support.ts';
import { expect, fixtures, openForm, settled, signIn, test } from './support.ts';

/** A read that the server has answered and the page has not got yet. */
interface Held {
	/** Resolves when the page asked. */
	asked: Promise<void>;
	/** Give the page the old answer, and let later reads through. */
	release: () => Promise<void>;
}

/**
 * Hold the next read of a record back, as a slow network would.
 *
 * @param page - The page.
 * @param path - The read's path.
 * @returns The held read.
 */
async function hold(page: Page, path: string): Promise<Held> {
	let ask: () => void;
	let go: () => void;
	const asked = new Promise<void>((resolve) => (ask = resolve));
	const released = new Promise<void>((resolve) => (go = resolve));
	let answered = Promise.resolve();
	const match = (url: URL) => url.pathname === path;
	const handler = async (route: Route): Promise<void> => {
		if (route.request().method() !== 'GET') return route.fallback();
		const old = await route.fetch();
		ask();
		answered = released.then(() => route.fulfill({ response: old }));
		return answered;
	};
	await page.route(match, handler, { times: 1 });
	return {
		asked,
		release: async () => {
			go();
			await answered;
			await page.clock.runFor('00:01');
		}
	};
}

for (const [kind, at, read, needs] of [
	['regions', '/sites/regions', '', {}],
	['devices', '/devices', '/record', { address: '192.0.2.233' }]
] as const) {
	test(`DB-003: a read that began before a save of ${kind} never brings the old values back`, async ({
		page,
		request
	}) => {
		const csrf = await adminCsrf(request);
		const record = await make(request, csrf, kind, needs);
		const path = `/api/v1/${kind}/${record.id}`;
		await page.clock.install();
		await signIn(page);
		await page.goto(`${at}/${record.id}/edit`);
		await settled(page);
		const slow = await hold(page, `${path}${read}`);
		await comeBack(page);
		await slow.asked;
		await page.getByLabel('Name', { exact: true }).fill(`${record.name}-new`);
		await page.getByRole('button', { name: 'Save changes' }).click();
		await expect(page.getByTestId(/-saved$/)).toContainText('Saved');
		await slow.release();
		await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Edit ${record.name}-new`);
		await expect(page.getByTestId('newer-version')).toHaveCount(0); // one's own save
		// Retire acts on the version that was saved, so it is not refused.
		await page.getByRole('button', { name: /^Retire / }).click();
		await page.getByRole('button', { name: /^Yes, retire/ }).click();
		await expect(page).not.toHaveURL(/\/edit$/);
	});
}

test('DB-003: the same for a restored region and for an annotation', async ({ page, request }) => {
	const csrf = await adminCsrf(request);
	const region = await make(request, csrf, 'regions');
	const path = `/api/v1/regions/${region.id}`;
	expect((await request.delete(path, { headers: csrf })).ok()).toBe(true);
	await page.clock.install();
	await signIn(page);
	await page.goto(`/sites/regions/${region.id}/edit`);
	await settled(page);
	const first = await hold(page, path);
	await comeBack(page);
	await first.asked;
	await page.getByRole('button', { name: 'Restore region' }).click();
	await expect(page.getByTestId('place-saved')).toContainText('retired');
	await first.release();
	await expect(page.getByRole('button', { name: 'Retire region' })).toBeVisible();
	expect((await request.delete(path, { headers: csrf })).ok()).toBe(true);

	const id = fixtures().interfaces['access10/Gi1/0/1'];
	await page.goto(`/interfaces/${id}`);
	await settled(page);
	await openForm(page);
	const second = await hold(page, `/api/v1/interfaces/${id}/annotation`);
	await comeBack(page);
	await second.asked;
	await page.getByLabel('vakr tags').fill('e2e-race');
	await page.getByRole('button', { name: 'Save annotation' }).click();
	await expect(page.getByTestId('annotation-saved')).toContainText('Saved');
	await second.release();
	await expect(page.getByTestId('classification')).toContainText('e2e-race');
	await expect(page.getByTestId('newer-version')).toHaveCount(0);
});

test('DB-003: a form that is behind the page says so, and Reload brings it level', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const region = await make(request, csrf, 'regions');
	const path = `regions/${region.id}`;
	await page.clock.install();
	await signIn(page);
	await page.goto(`/sites/${path}/edit`);
	await settled(page);
	const name = page.getByLabel('Name', { exact: true });
	const line = page.getByTestId('newer-version');
	await page.getByRole('button', { name: 'Retire region' }).click();
	await expect(line).toHaveCount(0);
	const renamed = `${region.name}-theirs`;
	await change(request, csrf, path, { version: region.version, name: renamed });
	await comeBack(page);
	await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Edit ${renamed}`);
	await expect(name).toHaveValue(region.name);
	await expect(line).toContainText('There is a newer version');
	// The question was about the old version, so it is taken back.
	await expect(page.getByRole('button', { name: /^Yes, retire/ })).toHaveCount(0);
	await line.getByRole('button', { name: 'Reload' }).click();
	await expect(name).toHaveValue(renamed);
	await expect(line).toHaveCount(0);
	expect((await request.delete(`/api/v1/${path}`, { headers: csrf })).ok()).toBe(true);
});
