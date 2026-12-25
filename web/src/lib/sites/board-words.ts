/**
 * What the lines of a board say: how many devices at how many sites, which of them have trouble, and what
 * the squares stand for (UI-008, UI-009; Appendix E.62 #4, E.63 #31).
 *
 * @example
 * ```ts
 * placesText(answer.sites); // '57 devices: 56 at 4 sites, 1 without a site.'
 * ```
 *
 * @packageDocumentation
 */
import type { SiteSummary } from '#lib/api/types.ts';
import { some } from '#lib/format/counts.ts';
import { isUnknown } from './trouble.ts';

/**
 * Say how many devices there are, and at how many sites. A site without a device is not among them, and the
 * devices without a site are at none.
 *
 * @param sites - The answer's sites.
 * @returns Such as `57 devices: 56 at 4 sites, 1 without a site.`
 */
export function placesText(sites: readonly SiteSummary[]): string {
	const at = sites.filter((s) => s.site_id !== null && s.devices > 0);
	const loose = sites.find((s) => s.site_id === null)?.devices ?? 0;
	const count = at.reduce((n, s) => n + s.devices, 0);
	const said = (n: number) => `${n.toLocaleString('en')} ${n === 1 ? 'device' : 'devices'}`;
	const places = some(at.length, 'site');
	if (loose === 0) return `${said(count)} at ${places}.`;
	if (count === 0) return `${said(loose)} without a site.`;
	return `${said(count + loose)}: ${count.toLocaleString('en')} at ${places}, ${loose} without a site.`;
}

/**
 * Say what the squares below the tiles stand for: as many as there are squares (E.62 #4).
 *
 * @param calm - What has a square of its own.
 * @returns Such as `2 sites with no trouble, 2 sites without a device, the devices without a site: one square each`.
 */
export function calmText(calm: readonly SiteSummary[]): string {
	const places = calm.filter((s) => s.site_id !== null);
	const empty = places.filter((s) => s.devices === 0).length;
	const parts = [
		places.length > empty ? `${some(places.length - empty, 'site')} with no trouble` : '',
		empty > 0 ? `${some(empty, 'site')} without a device` : '',
		places.length < calm.length ? 'the devices without a site' : ''
	].filter(Boolean);
	const text = `${parts.join(', ')}: one square each`;
	return text.charAt(0).toUpperCase() + text.slice(1);
}

/**
 * Say how many sites have trouble, and how many only have devices that nobody can judge. The devices without
 * a site are no site, and are named apart.
 *
 * @param hurt - The sites with a tile.
 * @returns Such as `5 sites have trouble. 1 site has devices that are unknown.`
 */
export function hurtText(hurt: readonly SiteSummary[]): string {
	const inTrouble = (s: SiteSummary) =>
		s.states.some((c) => c.bucket === 'attention' && !isUnknown(c.label));
	const places = hurt.filter((s) => s.site_id !== null);
	const loose = hurt.find((s) => s.site_id === null);
	const known = places.filter(inTrouble).length;
	const dark = places.length - known;
	const sites = (n: number) => `${n} ${n === 1 ? 'site has' : 'sites have'}`;
	const words = [known === 0 ? 'No site has trouble.' : `${sites(known)} trouble.`];
	if (dark > 0) words.push(`${sites(dark)} devices that are unknown.`);
	if (loose)
		words.push(`Devices without a site ${inTrouble(loose) ? 'have trouble' : 'are unknown'}.`);
	return words.join(' ');
}
