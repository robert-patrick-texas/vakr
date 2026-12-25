/**
 * Sites and devices for the unit tests of the lists and the squares (E.62). No page loads this.
 *
 * @packageDocumentation
 */
import type { DeviceRow, SiteSummary, StateCount, TroubleRow } from '#lib/api/types.ts';

const LOOK: Record<string, [string, string, number, string]> = {
	Down: ['red', '✖', 10, 'attention'],
	'Packet loss': ['amber', '▲', 30, 'attention'],
	'Unknown — collector unavailable': ['amber', '?', 20, 'attention'],
	OK: ['green', '✔', 100, 'active']
};
const lookOf = (label: string) => LOOK[label] ?? ['gray', '○', 200, 'offline'];
export const NOBODY = 'Unknown — collector unavailable';

/**
 * Count devices in one state.
 *
 * @param label - The API's label.
 * @param count - How many.
 * @returns The count.
 */
export const state = (label: string, count: number): StateCount => {
	const [color, icon, , bucket] = lookOf(label);
	return { label, count, color, icon, bucket };
};
const status = (label: string) => {
	const [color, icon, severity, bucket] = lookOf(label);
	return { label, color, icon, severity, bucket, row: null } as TroubleRow['status'];
};
/**
 * Build a device in trouble.
 *
 * @param name - Its name, and its UUID.
 * @param label - Its state.
 * @param over - Fields to replace.
 * @returns The row.
 */
export const trouble = (
	name: string,
	label: string,
	over: Partial<TroubleRow> = {}
): TroubleRow => ({
	device_id: name,
	name,
	kind: 'switch',
	status: status(label),
	status_since: null,
	key_device: false,
	place: null,
	...over
});
/**
 * Build a row of the device list.
 *
 * @param name - Its name, and its UUID.
 * @param label - Its state.
 * @param over - Fields to replace.
 * @returns The row.
 */
export const device = (name: string, label = 'OK', over: Partial<DeviceRow> = {}): DeviceRow =>
	({
		device_id: name,
		name,
		address: '192.0.2.1',
		status: status(label),
		key_device: false,
		place: null,
		kind: 'switch',
		...over
	}) as DeviceRow;

/**
 * Build one site at a glance.
 *
 * @param name - Its name, and its UUID; blank for the devices without a site.
 * @param states - Label and count of each state.
 * @param rows - The devices in trouble that have a name; the API gives 12 at most.
 * @returns The site.
 */
export function site(
	name: string,
	states: [string, number][],
	rows: TroubleRow[] = []
): SiteSummary {
	const counts = states.map(([label, n]) => state(label, n));
	const bad = counts.filter((s) => s.bucket === 'attention').reduce((n, s) => n + s.count, 0);
	const devices = counts.reduce((n, s) => n + s.count, 0);
	return {
		site_id: name || null,
		name: name || 'No site',
		code: null,
		region: null,
		devices,
		counts: { attention: bad, active: devices - bad, offline: 0 },
		states: counts,
		kinds: [{ kind: 'switch', known: true, devices, trouble: bad, states: counts }],
		trouble: rows.slice(0, 12),
		trouble_total: bad
	} as SiteSummary;
}

/**
 * Build many devices in one state of trouble.
 *
 * @param n - How many.
 * @param label - Their state.
 * @returns The rows.
 */
export const many = (n: number, label: string) =>
	Array.from({ length: n }, (_, i) => trouble(`s${i}`, label));
