/**
 * Helpers of the tests of custom pages: make a page on a server, open it, and watch its requests
 * (UI-004, ADR-041, Appendix E.63).
 *
 * @packageDocumentation
 */
import { expect, type Page, type Request } from '@playwright/test';
import { ADMIN, passwordOf } from './support.ts';
import { unique } from './kiosk-support.ts';

/** A section's body: its kind, its title, and what differs from the usual choices. */
export type Body = Record<string, unknown>;

/**
 * Write a section's body.
 *
 * @param kind - Its kind.
 * @param title - Its title.
 * @param more - Its other choices.
 * @returns The body.
 */
export const section = (kind: string, title: string, more: Body = {}): Body => ({
	kind,
	title,
	...more
});

/** A page that a test made. */
export interface MadePage {
	id: string;
	name: string;
	version: number;
	csrf: Record<string, string>;
}

/**
 * Sign in on a server, and make a custom page there.
 *
 * @param page - The browser's page: its cookies are signed in after it.
 * @param base - The server.
 * @param widgets - The sections.
 * @param more - `about`, or another field of the page.
 * @param user - Who makes it.
 * @returns The page.
 */
export async function makePage(
	page: Page,
	base: string,
	widgets: Body[],
	more: Body = {},
	user = ADMIN
): Promise<MadePage> {
	const session = await page.request.post(`${base}/api/v1/auth/login`, {
		data: { username: user, password: passwordOf(user) }
	});
	const csrf = { 'X-CSRF-Token': ((await session.json()) as { csrf_token: string }).csrf_token };
	const name = unique('page');
	const made = await page.request.post(`${base}/api/v1/dashboards`, {
		data: { name, widgets, ...more },
		headers: csrf
	});
	expect(made.status(), await made.text()).toBe(201);
	const { id, version } = (await made.json()) as { id: string; version: number };
	return { id, name, version, csrf };
}

/** What a page asked for: graphs and plots, and how many at one time. */
export interface Watched {
	/** Paths with their queries, in the order they were asked. */
	asked: string[];
	/** The most that ran at one time. */
	most: number;
}

/** Routes whose requests go through the gate of a page (E.63 #3). */
const GATED = /\/api\/v1\/(latency|site-summaries|(devices|interfaces)\/.*history\/)/;

/**
 * Watch the requests for graphs and plots.
 *
 * @param page - The page, before it opens.
 * @returns What was asked so far; it fills as the page works.
 */
export function watchGraphs(page: Page): Watched {
	const seen: Watched = { asked: [], most: 0 };
	const running = new Set<Request>();
	const gated = (r: Request) => GATED.test(new URL(r.url()).pathname);
	page.on('request', (r) => {
		if (!gated(r)) return;
		const { pathname, search } = new URL(r.url());
		seen.asked.push(pathname + search);
		running.add(r);
		seen.most = Math.max(seen.most, running.size);
	});
	const ended = (r: Request) => void running.delete(r);
	page.on('requestfinished', ended);
	page.on('requestfailed', ended);
	return seen;
}

/**
 * A section of the open page, by its title.
 *
 * @param page - The page.
 * @param title - The title.
 * @returns The section.
 */
export const sectionOf = (page: Page, title: string) =>
	page.locator('[data-section]').filter({ has: page.getByRole('heading', { name: title, exact: true, level: 2 }) }); // prettier-ignore

/**
 * Hold some answers of the API for a while.
 *
 * @param page - The page.
 * @param path - Which ones.
 * @param ms - How long.
 */
export async function hold(page: Page, path: string, ms: number): Promise<void> {
	await page.route(path, async (route) => {
		await new Promise((done) => setTimeout(done, ms));
		await route.continue().catch(() => undefined);
	});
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
