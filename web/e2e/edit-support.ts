/**
 * Helpers of the tests that edit a record while someone else changes it (DB-003).
 *
 * @packageDocumentation
 */
import { expect, type APIRequestContext, type Page } from '@playwright/test';
import { unique } from './kiosk-support.ts';

/** Each form: the API's word, the page, the field changed, its label, and what a new record needs. */
export const FORMS = [
	['regions', '/sites/regions', 'description', 'Description', {}],
	['sites', '/sites', 'description', 'Description', {}],
	['devices', '/devices', 'comment', 'Comment', { address: '192.0.2.231' }],
	['dashboards', '/dashboards', 'description', 'Description', { widgets: [] }]
] as const;

/** A record made for one test. */
export interface Made {
	id: string;
	name: string;
	version: number;
}

/**
 * Add a record through the API.
 *
 * @param request - A request context signed in as the admin.
 * @param csrf - Its CSRF header.
 * @param kind - Such as `regions`.
 * @param data - What it needs besides a name.
 * @returns The record.
 */
export async function make(
	request: APIRequestContext,
	csrf: Record<string, string>,
	kind: string,
	data: object = {}
): Promise<Made> {
	const body = { data: { name: unique('e2e-edit'), ...data }, headers: csrf };
	const made = await request.post(`/api/v1/${kind}`, body);
	expect(made.status(), await made.text()).toBe(201);
	return (await made.json()) as Made;
}

/**
 * Change a record as someone else would, in another tab.
 *
 * @param request - A request context signed in as the admin.
 * @param csrf - Its CSRF header.
 * @param path - Such as `regions/<uuid>`.
 * @param data - The version and the change.
 */
export async function change(
	request: APIRequestContext,
	csrf: Record<string, string>,
	path: string,
	data: object
): Promise<void> {
	const answer = await request.patch(`/api/v1/${path}`, { data, headers: csrf });
	expect(answer.status(), await answer.text()).toBe(200);
}

/**
 * Leave the tab for a while and come back to it.
 *
 * @param page - The page, with a fake clock.
 */
export async function comeBack(page: Page): Promise<void> {
	await page.clock.fastForward('00:15');
	await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')));
	await page.clock.runFor('00:01');
}
