/**
 * Why vakr-api refused to queue an operation, in one sentence (API-011, E.32, E.85).
 *
 * @example
 * ```ts
 * explain(error); // 'Not possible: core1 has no SNMP credential, ....'
 * ```
 *
 * @packageDocumentation
 */
import { ApiFailure } from '#lib/api/errors.ts';

/**
 * Say why the API refused a request.
 *
 * @param error - What the request threw.
 * @returns One sentence.
 */
export function explain(error: unknown): string {
	if (!(error instanceof ApiFailure)) return 'The request failed.';
	if (error.kind === 'forbidden')
		return 'Permission denied: only an operator or an admin may do this.';
	if (error.kind === 'conflict') return `Not possible: ${error.message}.`;
	if (error.kind === 'unavailable')
		return `vakr-api is unavailable: ${error.message}. Nothing was queued.`;
	return `Refused: ${error.message}.`;
}
