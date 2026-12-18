/**
 * The old Collectors page's address: the page is now Health (E.45 #44).
 *
 * @packageDocumentation
 */
import { redirect } from '@sveltejs/kit';

/**
 * Send the browser to `/health`, keeping any bookmark working.
 */
export function load(): never {
	redirect(308, '/health');
}
