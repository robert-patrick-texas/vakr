/**
 * The sites of an enterprise as `GET /site-summaries` gives them: 86 sites and 2,600 devices, five of
 * the sites in trouble (Appendix E.60 #15, E.62 #4), and the devices of each site by name. The seed is far
 * smaller.
 *
 * @packageDocumentation
 */
import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import { rewrite } from './support.ts';

const LOOK = {
	Down: { bucket: 'attention', color: 'red', icon: '✖', severity: 10, row: 4 },
	'Packet loss': { bucket: 'attention', color: 'amber', icon: '▲', severity: 30, row: 6 },
	OK: { bucket: 'active', color: 'green', icon: '✔', severity: 100, row: 10 }
} as const;
type Label = keyof typeof LOOK;

/** The devices of one kind at a site, by state. */
interface Kind {
	kind: string;
	states: Partial<Record<Label, number>>;
}

const count = (label: Label, n: number) => {
	const { bucket, color, icon } = LOOK[label];
	return { label, bucket, color, icon, count: n };
};
const sum = (kinds: Kind[], label: Label) => kinds.reduce((n, k) => n + (k.states[label] ?? 0), 0);
const LABELS = Object.keys(LOOK) as Label[];

/**
 * Build one site at a glance.
 *
 * @param name - Its name.
 * @param kinds - Its devices by kind and state.
 * @returns The site.
 */
function site(name: string, kinds: Kind[]) {
	const statesOf = (some: Kind[]) =>
		LABELS.map((l) => count(l, sum(some, l))).filter((s) => s.count > 0);
	const bad = sum(kinds, 'Down') + sum(kinds, 'Packet loss');
	const devices = bad + sum(kinds, 'OK');
	const trouble = LABELS.filter((l) => l !== 'OK').flatMap((label) =>
		kinds.flatMap(({ kind, states }) =>
			Array.from({ length: states[label] ?? 0 }, (_, i) => ({
				device_id: randomUUID(),
				name: `${name.toLowerCase().replaceAll(' ', '-')}-${kind}-${i + 1}`,
				kind,
				status: { label, ...LOOK[label] },
				status_since: label === 'Down' ? new Date(Date.now() - 1_800_000).toISOString() : null,
				key_device: false,
				place: null
			}))
		)
	);
	return {
		site_id: randomUUID(),
		name,
		code: null,
		region: 'Americas > Central',
		devices,
		counts: { attention: bad, active: devices - bad, offline: 0 },
		states: statesOf(kinds),
		kinds: kinds.map((k) => ({
			kind: k.kind,
			known: true,
			devices: LABELS.reduce((n, l) => n + (k.states[l] ?? 0), 0),
			trouble: (k.states.Down ?? 0) + (k.states['Packet loss'] ?? 0),
			states: statesOf([k])
		})),
		trouble: trouble.slice(0, 12),
		trouble_total: bad
	};
}

/**
 * The part of the answer that says what stands where.
 *
 * @returns 86 sites, 2,600 devices, and their counts.
 */
function enterprise() {
	const calm = (name: string, n: number) => site(name, [{ kind: 'switch', states: { OK: n } }]);
	const sites = [
		site('Mesa Campus', [
			{ kind: 'switch', states: { Down: 171, OK: 303 } },
			{ kind: 'router', states: { 'Packet loss': 2, OK: 44 } }
		]),
		site('Nova Campus', [
			{ kind: 'switch', states: { OK: 300 } },
			{ kind: 'router', states: { 'Packet loss': 2, OK: 8 } }
		]),
		site('Delta Plant', [{ kind: 'switch', states: { Down: 2, 'Packet loss': 1, OK: 38 } }]),
		site('Harbor Office', [{ kind: 'switch', states: { Down: 2, 'Packet loss': 1, OK: 5 } }]),
		site('Quarry Office', [{ kind: 'switch', states: { 'Packet loss': 4, OK: 5 } }]),
		...[380, 240, 62].map((n, i) => calm(`Campus ${i + 1}`, n)),
		...Array.from({ length: 20 }, (_, i) => calm(`Plant ${i + 1}`, 32)),
		...Array.from({ length: 57 }, (_, i) => calm(`Office ${i + 1}`, 6))
	];
	const rest = 2600 - sites.reduce((n, s) => n + s.devices, 0);
	sites.push(calm('Annex', rest));
	const attention = sites.reduce((n, s) => n + s.trouble_total, 0);
	const counts = { attention, active: 2600 - attention, offline: 0 };
	return { sites, devices: 2600, counts, truncated: false };
}

/**
 * Answer as an enterprise's vakr does: its sites at a glance, and the names of a site's devices.
 *
 * @param page - The page, before it opens.
 * @returns The UUIDs of the sites whose names were asked for.
 */
export async function asEnterprise(page: Page): Promise<string[]> {
	const answer = enterprise();
	const asked: string[] = [];
	await rewrite(page, /\/site-summaries$/, (json: object) => Object.assign(json, answer));
	await page.route(/\/api\/v1\/devices\?site=/, async (route) => {
		const id = new URL(route.request().url()).searchParams.get('site') ?? '';
		asked.push(id);
		const site = answer.sites.find((s) => s.site_id === id);
		const real = await page.request.get(`${new URL(page.url()).origin}/api/v1/devices?limit=1`);
		const json = (await real.json()) as { rows: object[] };
		const named = site?.trouble ?? [];
		const calm = Array.from({ length: (site?.devices ?? 0) - named.length }, (_, i) => ({
			...json.rows[0],
			device_id: randomUUID(),
			name: `${site?.name}-ok-${i + 1}`,
			status: { label: 'OK', ...LOOK.OK }
		}));
		const rows = [...named.map((r) => ({ ...json.rows[0], ...r })), ...calm];
		await route.fulfill({ json: { ...json, rows } });
	});
	return asked;
}
