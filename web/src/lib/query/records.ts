/**
 * Putting a saved record on its page (DB-003).
 *
 * @packageDocumentation
 */
import type { QueryClient } from '@tanstack/svelte-query';

/** What every stored record has. */
interface Stored {
	id: string;
}

/**
 * Show a record as a save answered it.
 *
 * A background read that began before the save is dropped first: its answer
 * would put the old values, and the old version, back on the page.
 *
 * @param client - The page's query client.
 * @param read - The record's read, such as `site-record`.
 * @param record - The stored record.
 */
export async function showSaved(
	client: QueryClient,
	read: 'annotation' | 'device-record' | 'region-record' | 'site-record',
	record: Stored
): Promise<void> {
	const queryKey = [read, record.id];
	await client.cancelQueries({ queryKey });
	client.setQueryData(queryKey, record);
}
