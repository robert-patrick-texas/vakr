/**
 * When a kiosk display should warn that its token ends soon (Appendix E.31).
 *
 * A kiosk token lives 30 days by default and nobody watches the display's
 * sign-in, so for the last 7 days the display says on screen when the
 * token expires, which gives an admin a week to hand over a new one. The
 * display shows that time in the master time zone (`formatZoned`, ADR-039).
 *
 * @example
 * ```ts
 * expiresSoon('2026-10-25T00:00:00Z', Date.parse('2026-10-21T00:00:00Z')); // Date
 * ```
 *
 * @packageDocumentation
 */

/** Warn this long before the token expires. */
export const EXPIRY_WARNING_MS = 7 * 24 * 3600 * 1000;

/**
 * Return the expiry when it is within the warning window.
 *
 * @param expiresAt - The token's expiry (ISO 8601), or null when unknown.
 * @param now - Milliseconds since the epoch.
 * @returns The expiry, or null when it is further away or unknown.
 */
export function expiresSoon(expiresAt: string | null, now: number): Date | null {
	if (expiresAt === null) return null;
	const at = Date.parse(expiresAt);
	return Number.isFinite(at) && at - now <= EXPIRY_WARNING_MS ? new Date(at) : null;
}
