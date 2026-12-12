/**
 * What to read again after a site or a region changed (META-006, META-014).
 *
 * @packageDocumentation
 */
import type { QueryClient } from '@tanstack/svelte-query';

/** The reads that name a site or its region's path, which changes with any region above it. */
const NAMED_IN = ['catalog', 'devices', 'device', 'wan', 'overview', 'search', 'dashboard-view'];

/**
 * Read every list that names a place again.
 *
 * @param client - The page's query client.
 */
export function refreshPlaces(client: QueryClient): void {
	for (const key of NAMED_IN) void client.invalidateQueries({ queryKey: [key] });
}
