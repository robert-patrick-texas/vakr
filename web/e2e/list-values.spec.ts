/**
 * No value of a list goes away (12.3, 12.5, UI-002, UI-005, Appendix E.59 #1, #2): what the API
 * gives for a row stands in that row, or in the row that opens under it.
 *
 * The test reads the answer that the page itself got, so both speak of one moment.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { expect, settled, signIn, test } from './support.ts';

interface Reading {
	text: string;
	value: unknown;
}

interface InterfaceRow {
	ref: {
		device: string;
		name: string;
		alias: string;
		description: string;
		carrier: string | null;
		carrier_circuit_id: string | null;
		site: string | null;
		keyword: string | null;
		markers: string[];
	};
	current: Record<string, Reading> & { link: { word: string }; lifecycle: string };
	addresses: string[];
	if_index: number | null;
}

const MARKS: Record<string, string> = {
	sticky: 'Sticky',
	WAN: 'WAN',
	high: 'High priority',
	primary: 'Primary'
};

/** A row's text with single spaces, as a person reads it. */
type Said = (row: number) => Promise<string>;

/**
 * Open a list, and return the rows of the answer that it shows.
 *
 * @param page - The page.
 * @param path - The list's address.
 * @param endpoint - The path of the API's list.
 * @returns The rows, and how to read one from the page.
 */
async function open<R>(page: Page, path: string, endpoint: string): Promise<[R[], Said]> {
	const answer = page.waitForResponse((r) => new URL(r.url()).pathname === endpoint);
	await page.goto(path);
	const { rows } = (await (await answer).json()) as { rows: R[] };
	await settled(page);
	const shown = page.locator('main table tbody tr:not([data-more])');
	const said = async (row: number) =>
		((await shown.nth(row).textContent()) ?? '').replace(/\s+/g, ' ');
	return [rows, said];
}

/**
 * Every value that the API gives for an interface.
 *
 * @param r - The row.
 * @param without - What this list has never shown.
 * @returns The texts to look for.
 */
function valuesOf(r: InterfaceRow, without: readonly string[] = []): string[] {
	const { ref, current } = r;
	const readings = [
		'in_rate',
		'out_rate',
		'in_util',
		'out_util',
		'in_pps',
		'out_pps',
		'errors',
		'discards',
		'age'
	]
		.concat('in_capacity', 'out_capacity')
		.filter((name) => !without.includes(name))
		.map((name) => current[name]?.text ?? `no ${name}`);
	const about = without.includes('about')
		? []
		: [ref.alias, ref.description, current.lifecycle, ...r.addresses].concat(
				ref.markers.map((m) => MARKS[m] ?? m),
				ref.keyword ? [`by keyword ${ref.keyword}`] : []
			);
	return [ref.device, ref.name, current.link.word, String(current['state']?.value)]
		.concat(readings, about, ref.site ?? [], ref.carrier ?? [], ref.carrier_circuit_id ?? [])
		.filter(Boolean);
}

test('E.59 #1: two lines hold every value of an interface', async ({ page }) => {
	await signIn(page);
	const list = '/api/v1/interfaces';
	const [rows, said] = await open<InterfaceRow>(page, '/interfaces?view=two&limit=50', list);
	expect(rows.length).toBeGreaterThan(30);
	for (const [i, r] of rows.entries()) {
		const text = await said(i);
		const missing = valuesOf(r).filter((value) => !text.includes(value));
		expect(missing, text).toEqual([]);
		expect(text).toContain(`ifIndex ${r.if_index}`);
	}
});

test('E.59 #2: one line and the row that opens hold every value of an interface', async ({
	page
}) => {
	await signIn(page);
	const list = '/api/v1/interfaces';
	const [rows, said] = await open<InterfaceRow>(page, '/interfaces?view=one&limit=25', list);
	for (const [i, r] of rows.slice(0, 12).entries()) {
		const button = page.getByRole('button', {
			name: `More about ${r.ref.device} ${r.ref.name}`,
			exact: true
		});
		await button.click();
		const rest = ((await page.locator('tr[data-more]').textContent()) ?? '').replace(/\s+/g, ' ');
		const text = `${await said(i)} ${rest}`;
		const missing = valuesOf(r).filter((value) => !text.includes(value));
		expect(missing, text).toEqual([]);
		await button.click();
	}
});

test('E.59 #8: the WAN page holds every value of a circuit', async ({ page }) => {
	await signIn(page);
	const [rows, said] = await open<InterfaceRow>(page, '/wan', '/api/v1/wan-circuits');
	expect(rows).toHaveLength(3);
	for (const [i, r] of rows.entries()) {
		const text = await said(i);
		const missing = valuesOf(r, ['in_pps', 'out_pps', 'about']).filter((v) => !text.includes(v));
		expect(missing, text).toEqual([]);
	}
});

test('E.59 #1, #5: the device list holds every value of a device', async ({ page }) => {
	interface DeviceRow extends Record<string, unknown> {
		name: string;
		address: string;
		tags: string[];
		status: { label: string };
	}
	await signIn(page);
	const [rows, said] = await open<DeviceRow>(page, '/devices', '/api/v1/devices');
	const readings = [
		'site',
		'region',
		'icmp',
		'loss',
		'snmp',
		'uptime',
		'interfaces',
		'last_poll'
	].concat('age', 'freshness', 'collector', 'interval');
	for (const [i, r] of rows.entries()) {
		const text = await said(i);
		const values = readings
			.map((name) => r[name] as Reading)
			// A missing region has never had a line of its own.
			.filter((reading, n) => reading.value !== null || readings[n] !== 'region')
			.map((reading) => reading.text)
			.concat(r.name, r.address, r.tags);
		expect(
			values.filter((value) => !text.includes(value)),
			text
		).toEqual([]);
		// The label in few words: "Packet loss" reads "packet loss", after "Degraded:" for the ear.
		const label = r.status.label.replace(/ \((.*)\)$/, ' — $1').toLowerCase();
		expect(text.toLowerCase()).toContain(label);
	}
});
