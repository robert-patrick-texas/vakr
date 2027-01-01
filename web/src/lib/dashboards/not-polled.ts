/**
 * Words for a device that the collectors of a section do not poll (Appendix E.87 #7; MPOS-006).
 *
 * The API leaves out a collector that is Off for a device. That is no outage of the device, and no fault
 * of the collector.
 *
 * @packageDocumentation
 */
import type { DelayCollector } from '#lib/api/types.ts';
import { collectorName } from '#lib/format/collector-name.ts';

/**
 * Say which collectors do not poll a device.
 *
 * @param collectors - Every collector of the page.
 * @param who - The UUIDs of those that are drawn.
 * @returns Such as `Not polled by East.`
 */
export function notPolledBy(collectors: readonly DelayCollector[], who: readonly string[]): string {
	const names = collectors.filter((c) => who.includes(c.collector_id)).map(collectorName);
	return `Not polled by ${names.join(' and ') || 'this collector'}.`;
}
