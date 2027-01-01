/**
 * Answers of the API to a check, for the specs of Check now (MPOS-011, E.85): the e2e harness runs
 * no collector.
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import { fixtures } from './support.ts';

const ASKED = '2026-10-21T12:00:00Z';
const CISCO = 'Cisco IOS Software [Cupertino], Catalyst L3 Switch Software, Version 17.12.4';

/**
 * What each collector answers: east reached the device, and west did not.
 *
 * @param name - The name that the device gives.
 * @param down - Whether the other node can't be reached at all.
 * @returns The two answers.
 */
function answers(name: string, down: boolean): Record<string, unknown>[] {
	const { collectors } = fixtures();
	const none = { name: null, description: null, uptime_ticks: null, object_id: null };
	const from = (position: string) => ({
		collector_id: collectors[position],
		position,
		asked_at: ASKED,
		error: null
	});
	const seen = {
		name,
		description: CISCO,
		uptime_ticks: 123_120_000,
		object_id: '1.3.6.1.4.1.9.1.2435'
	};
	return [
		{
			...from('east'),
			ping: { sent: 1, rtt_us: 900, error: null },
			snmp: { rtt_us: 12_400, error: null, ...seen }
		},
		down
			? {
					...from('west'),
					ping: null,
					snmp: null,
					error: "the other node can't be reached: timed out"
				}
			: {
					...from('west'),
					ping: { sent: 3, rtt_us: null, error: 'no answer to 3 pings' },
					snmp: { rtt_us: null, error: 'no answer within 2 s, 2 attempts', ...none }
				}
	];
}

/**
 * A check in a given state, as the API answers it.
 *
 * @param name - The device's seeded name.
 * @param n - Makes the operation's UUID; in the second one the other node can't be reached.
 * @param state - The state.
 * @returns The answer body.
 */
function check(name: string, n: number, state: string): Record<string, unknown> {
	const { collectors, devices } = fixtures();
	const waits = state === 'queued';
	return {
		id: `0190a3c4-0000-7000-8000-0000000c${String(n).padStart(4, '0')}`,
		kind: 'check',
		device_id: devices[name],
		device_name: name,
		state,
		requested_by: 'e2e-operator',
		requested_at: ASKED,
		started_at: waits ? null : ASKED,
		finished_at: state === 'succeeded' ? ASKED : null,
		collector_id: waits ? null : collectors['east'],
		result: null,
		error: null,
		target_id: null,
		answer: state === 'succeeded' ? answers(name, n === 2) : []
	};
}

/**
 * Find the panel of Check now, and open the part of the page that holds it.
 *
 * @param page - The page of a device, or the list with ticked rows.
 * @returns The panel.
 */
export async function checkPanel(page: Page): Promise<Locator> {
	const panel = page.getByTestId('check-panel');
	await panel.waitFor({ state: 'attached' });
	const part = page.locator('details', { has: panel });
	for (const closed of await part.all()) {
		if ((await closed.getAttribute('open')) === null)
			await closed.locator('summary').first().click();
	}
	return panel;
}

/**
 * Answer the request for a check, then each read of its operations with the next state. As the API
 * does, a read has the operations that it names, and one that names none has other people's.
 *
 * @param page - The page.
 * @param names - The devices, in the order of the request. The first one has a new check, and each
 *   other one joins a check that somebody else asked for.
 * @returns The states that were served.
 */
export async function answerChecks(page: Page, names: string[]): Promise<string[]> {
	const served: string[] = [];
	const states = ['queued', 'running', 'succeeded'];
	const every = (state: string) => names.map((name, n) => check(name, n + 1, state));
	await page.route('**/api/v1/devices/check', (route) =>
		route.fulfill({
			status: 202,
			json: { queued: every('queued').slice(0, 1), waiting: every('queued').slice(1) }
		})
	);
	await page.route(/\/api\/v1\/operations\?.*(kind=check|id=)/, (route) => {
		const state = states[Math.min(served.length, states.length - 1)] ?? 'succeeded';
		served.push(state);
		const named = new URL(route.request().url()).searchParams.getAll('id');
		const rows = every(state).filter((op) => named.includes(String(op['id'])));
		return route.fulfill({
			json: { rows, page: { limit: 100, total: rows.length, next_cursor: null } }
		});
	});
	return served;
}
