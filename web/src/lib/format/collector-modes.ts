/**
 * How one collector polls a device, in words (MPOS-009, ADR-042; Appendix E.88).
 *
 * @example
 * ```ts
 * MODE_LABELS.ping; // 'Ping only'
 * ```
 *
 * @packageDocumentation
 */
import type { CollectorMode } from '#lib/api/types.ts';

/** The word for each mode, the fullest first. */
export const MODE_LABELS: Record<CollectorMode, string> = {
	on: 'On',
	ping: 'Ping only',
	off: 'Off'
};

/** The modes that a person chooses from, each with its word. */
export const MODE_CHOICES = Object.entries(MODE_LABELS) as [CollectorMode, string][];
