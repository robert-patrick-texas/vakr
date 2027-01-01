/**
 * The name of a collector as the pages write it (MPOS-008; Appendix E.63 #14).
 *
 * @packageDocumentation
 */
import type { DelayCollector } from '#lib/api/types.ts';

/**
 * Name a collector, the first letter large.
 *
 * @param c - The collector.
 * @returns Such as `East`.
 */
export function collectorName(c: Pick<DelayCollector, 'position'>): string {
	return c.position.charAt(0).toUpperCase() + c.position.slice(1);
}
