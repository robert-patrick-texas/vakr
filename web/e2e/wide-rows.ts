/**
 * Rows as wide as real ones get, for the tests of the lists on a laptop and on a wall (E.59): long
 * device names, ports that are not up, and values from an old sample, put in the API's answers.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { fixtures } from './support.ts';

/** The window of a laptop (E.59). */
export const HEIGHT = 640;
/** Its two usual widths. */
export const WIDTHS = [1351, 1265];
/** 45 characters, as a real name of a site, a role, a number and a domain has. */
export const LONG = 'dallas-dc1-distribution-switch-04.example.net';

/** Longer than any list shows whole, so that the cut decides the width. */
export const LONGER = `${LONG.slice(0, 33)}-in-the-west-wing.example.net`;
/** The words of a port that is not up: each has its own width (E.59 #6). */
export const WORDS = ['Down', 'Admin down', 'Unknown'] as const;
/** One of them. */
export type Word = (typeof WORDS)[number] | 'Up';

interface Reading {
	text: string;
	value: unknown;
	stale: boolean;
}

/** An interface's row, a device's row, or any other part of an answer. */
interface Part {
	name?: string;
	address?: string;
	status?: { label: string; color: string; icon: string };
	ref?: { device: string };
	current?: Record<string, object>;
}

/**
 * The state of a port: up, or not up since three days.
 *
 * @param word - Its word.
 * @returns The API's `link`.
 */
function lost(word: Word): object {
	const at = new Date(Date.now() - 3 * 86_400_000).toISOString();
	if (word === 'Up') return { word, level: 'good', since: null, last_traffic_at: at, reason: null };
	return {
		word,
		level: word === 'Down' ? 'attention' : 'neutral',
		since: word === 'Unknown' ? null : at,
		last_traffic_at: at,
		reason:
			word === 'Unknown' ? 'the device gives no SNMP answer; the last one was 5 min ago' : null
	};
}

/**
 * Make an interface's row as wide as real ones get: its port is not up since some days, and its
 * values are from an old sample.
 *
 * @param current - The row's current values, changed in place.
 * @param word - The state of its port.
 */
function wideValues(current: Record<string, object>, word: Word): void {
	for (const [name, part] of Object.entries(current)) {
		const reading = part as Reading | null;
		if (typeof reading?.text !== 'string' || reading.value === null) continue;
		current[name] = { ...reading, text: `${reading.text} (stale)`, stale: true };
	}
	current['link'] = lost(word);
}

/**
 * Give every device of an answer a long name, and every third row the widest values there are.
 *
 * @param part - The answer, or a part of it, changed in place.
 * @param word - The state of the ports in those rows.
 * @param name - The name.
 * @param stale - Make the values of those rows old too.
 * @param place - Which row of its list the part is.
 */
function widen(part: unknown, word: Word, name: string, stale: boolean, place = 0): void {
	if (Array.isArray(part)) part.forEach((one, i) => widen(one, word, name, stale, i));
	else if (typeof part === 'object' && part !== null) {
		const row = part as Part;
		if (row.ref?.device) row.ref.device = name;
		if (row.ref && row.current && place % 3 === 0) {
			if (stale) wideValues(row.current, word);
			else row.current['link'] = lost(word);
		}
		if (row.address && row.status) {
			row.name = name;
			if (place === 0)
				row.status = {
					...row.status,
					label: 'Packet loss and high latency',
					color: 'amber',
					icon: '▲'
				};
		}
		for (const inner of Object.values(part)) widen(inner, word, name, stale);
	}
}

/**
 * Answer the lists, the overview and the dashboards with long names and wide rows.
 *
 * @param page - The page, before it opens.
 * @param word - The state of every third port.
 * @param name - What each device is called.
 * @param stale - Make the values of those rows old too, which adds "(stale)" to each.
 */
export async function longNames(
	page: Page,
	word: Word = 'Down',
	name = LONG,
	stale = true
): Promise<void> {
	const lists =
		/\/api\/v1\/(devices|interfaces|wan-circuits|high-priority|overview)\?|\/view(\?|$)/;
	await page.unroute(lists);
	await page.route(lists, async (route) => {
		const answer = await route.fetch();
		const body: unknown = await answer.json();
		widen(body, word, name, stale);
		await route.fulfill({ response: answer, json: body });
	});
}

/**
 * What is wider than its place: the page, or the box around a table.
 *
 * @param page - The page.
 * @param name - What to call the page in a message.
 * @param boxes - Which boxes to look at.
 * @returns One line for each, with by how much.
 */
export async function sideways(
	page: Page,
	name: string,
	boxes = '.table-wrap, .card'
): Promise<string[]> {
	const found = await page.evaluate((selector) => {
		const root = document.documentElement;
		return [root, ...document.querySelectorAll(selector)]
			.map((e) => ({
				what: e === root ? 'the page' : (e.querySelector('caption') ?? e).textContent.trim(),
				by: e.scrollWidth - e.clientWidth
			}))
			.filter(({ by }) => by > 0)
			.map(({ what, by }) => `${what.slice(0, 40)}: ${by} px`);
	}, boxes);
	return found.map((line) => `${name}: ${line}`);
}

/**
 * The widgets of a dashboard with each table of a list on it.
 *
 * @returns Widget bodies.
 */
export function listWidgets(): unknown[] {
	const { interfaces, tags } = fixtures();
	return [
		{
			kind: 'pinned_interfaces',
			title: 'Uplinks',
			interfaces: [interfaces['core1/Gi0/0/1'], interfaces['core1/Gi0/0/2']]
		},
		{ kind: 'interface_selection', title: 'WAN circuits', criteria: { wan_only: true } },
		{ kind: 'device_selection', title: 'Wide devices', criteria: { tag_id: tags['wan'] } }
	];
}
