/**
 * Devices as the latency answer has them, for the tests of the plots.
 *
 * @packageDocumentation
 */
import type { DelayPosition, DelayRow } from '#lib/api/types.ts';

/** States as the API gives them. */
export const GREEN = {
	bucket: 'active',
	color: 'green',
	icon: '✔',
	label: 'OK',
	row: 1,
	severity: 0
} as const;
export const RED = {
	bucket: 'attention',
	color: 'red',
	icon: '✖',
	label: 'Down',
	row: 2,
	severity: 0
} as const;
export const AMBER = { ...RED, color: 'amber', icon: '▲', label: 'Packet loss' } as const;
export const GRAY = { ...GREEN, bucket: 'offline', color: 'gray', label: 'Maintenance' } as const;

/**
 * What one collector sees of a device that is well.
 *
 * @param change - What is different.
 * @returns The view.
 */
export function seen(change: Partial<DelayPosition> = {}): DelayPosition {
	return {
		collector_id: 'e', position: 'east', status: GREEN, reason: null, stands_out: false,
		measured_at: null, delay_ms: 20, loss_percent: 0, jitter_ms: 1, low_ms: 18, high_ms: 30,
		judged_delay_ms: 20, judged_jitter_ms: 1, usual_delay_ms: 20, usual_jitter_ms: 1,
		usual_reason: null, usual_computed_at: null, far: null, shaky: false, path: null, ...change
	}; // prettier-ignore
}

/**
 * A device.
 *
 * @param name - Its name, which is its ID too.
 * @param positions - What each collector sees.
 * @param place - Its site and region.
 * @returns The row.
 */
export function device(
	name: string,
	positions = [seen()],
	place: Partial<DelayRow> = {}
): DelayRow {
	return { device_id: name, name, positions, key_device: false, place: null,
		site: 'Mesa', site_id: 'mesa', region: 'West', ...place }; // prettier-ignore
}

/**
 * A delay that is far from its usual.
 *
 * @param times - How many times the usual it is.
 * @returns The move.
 */
export const far = (times: number) => ({ direction: times > 1 ? 'slower' : 'faster', large: true, by_ms: 1, times }) as const; // prettier-ignore
/** It gives no answer. */
export const down = seen({ status: RED, stands_out: true, delay_ms: null, loss_percent: 100 });
/** It is far slower than usual. */
export const slow = seen({
	status: AMBER,
	stands_out: true,
	delay_ms: 90,
	judged_delay_ms: 80,
	far: far(4)
});
