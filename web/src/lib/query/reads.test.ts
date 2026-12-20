/**
 * The hardware history's query: read again only after a new read lands (ADR-038, E.48).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { REFRESH } from './policy.ts';
import { hardwareHistoryQuery, newestRead } from './reads.ts';

describe('E.48: the history is keyed on the newest read', () => {
	const ID = '0190a3c4-0000-7000-8000-000000000001';

	it('takes the newest read of any set, by time and not by text', () => {
		const reads = [
			{ set_name: 'system', read_at: '2026-12-01T10:00:00.5Z' },
			{ set_name: 'entity-physical', read_at: '2026-12-01T10:00:02Z' },
			{ set_name: 'cisco-stackwise', read_at: '2026-12-01T10:00:01.25Z' }
		];
		expect(newestRead(reads)).toBe('2026-12-01T10:00:02Z');
		expect(newestRead([])).toBeNull();
	});

	it('keeps its key until a new read, and tries again only after a failure', () => {
		const before = hardwareHistoryQuery(ID, '2026-12-01T10:00:02Z');
		expect(before.queryKey).toEqual(['device-hardware-history', ID, '2026-12-01T10:00:02Z']);
		expect(hardwareHistoryQuery(ID, '2026-12-01T10:00:02Z').queryKey).toEqual(before.queryKey);
		expect(hardwareHistoryQuery(ID, '2026-12-02T10:00:00Z').queryKey).not.toEqual(before.queryKey);
		expect(hardwareHistoryQuery(ID, null).queryKey).toEqual(['device-hardware-history', ID, null]);
		expect(before.refetchInterval({ state: { status: 'success' } })).toBe(false);
		expect(before.refetchInterval({ state: { status: 'error' } })).toBe(REFRESH.detail);
	});
});
