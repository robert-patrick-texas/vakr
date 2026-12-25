/**
 * Names as long as real ones are, in every answer of the API (UI-011; Appendix E.62 #14): device names of 30 to
 * 45 characters in one domain, circuit IDs of 22, and ports with a sub-interface. The seed's names are far
 * shorter, and a page that is right with them may not be right with these.
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';

/** The domain that every device has. */
export const DOMAIN = '.net.example.com';

const ROLES: Record<string, string> = {
	core: 'core-rtr',
	dist: 'distribution-sw',
	access: 'access-sw-floor',
	branch: 'branch-wan-rtr',
	edge: 'internet-edge-rtr'
};

/**
 * The real-length name of a device of the seed.
 *
 * @param seed - Such as `access10`.
 * @returns Such as `hou-dc1-access-sw-floor-10.net.example.com`.
 */
export function realName(seed: string): string {
	const [, role = '', number = ''] = /^([a-z]+)-?([a-z0-9]+)$/.exec(seed) ?? [];
	return `hou-dc1-${ROLES[role] ?? role}-${number.padStart(2, '0')}${DOMAIN}`;
}

const DEVICE = /\b(core|dist|access|branch|edge)-?(\d+|[ab])\b/g;
const CIRCUIT = /\b(ACME|GLX)-(\d+)\b/g;
const PORT = /\b(Gi|Te)(\d)\/0\/(\d+)\b/g;

/**
 * Lengthen the names in one text of an answer.
 *
 * @param text - The text.
 * @returns The text with real-length names.
 */
export const lengthen = (text: string): string =>
	text
		.replace(DEVICE, (seed) => realName(seed))
		.replace(CIRCUIT, (id) => `${id}-HOU-DC1-000001`.slice(0, 22))
		.replace(PORT, (_, kind, slot, port) => `${kind}${slot}/0/${port}.310${Number(port) % 10}`);

/**
 * Lengthen every name in an answer, in place.
 *
 * @param part - The answer, or a part of it.
 * @returns The same part.
 */
function walk(part: unknown): unknown {
	if (typeof part === 'string') return lengthen(part);
	if (Array.isArray(part)) return part.map(walk);
	if (typeof part !== 'object' || part === null) return part;
	return Object.fromEntries(Object.entries(part).map(([key, value]) => [key, walk(value)]));
}

/**
 * Answer as a network with names of real length does.
 *
 * @param page - The page, before it opens.
 * @param change - Changes the answer of a path further, in place.
 */
export async function realNames(
	page: Page,
	change: (path: string, json: never) => void = () => {}
): Promise<void> {
	await page.route('**/api/v1/**', async (route) => {
		if (route.request().method() !== 'GET') return route.fallback();
		const answer = await route.fetch();
		if (!(answer.headers()['content-type'] ?? '').includes('json'))
			return route.fulfill({ response: answer });
		const json = walk(await answer.json());
		change(new URL(route.request().url()).pathname, json as never);
		return route.fulfill({ response: answer, json });
	});
}

/**
 * Read texts as the eye does: the letters that no box around them cuts off.
 *
 * @param places - The elements.
 * @returns The seen letters of each element that is on the screen.
 */
export async function seen(places: Locator): Promise<string[]> {
	return places.evaluateAll((all) => {
		const read = (place: Element) => {
			const texts = document.createTreeWalker(place, NodeFilter.SHOW_TEXT);
			let seen = '';
			for (let text = texts.nextNode(); text; text = texts.nextNode()) {
				const box = text.parentElement as HTMLElement;
				if (box.closest('.sr-only')) continue;
				let edge = Infinity;
				for (let around: HTMLElement | null = box; around; around = around.parentElement)
					if (getComputedStyle(around).overflowX !== 'visible')
						edge = Math.min(edge, around.getBoundingClientRect().right);
				for (let i = 0; i < (text.textContent ?? '').length; i++) {
					const letter = document.createRange();
					letter.setStart(text, i);
					letter.setEnd(text, i + 1);
					const { right, width } = letter.getBoundingClientRect();
					if (width > 0 && right <= edge + 0.5) seen += text.textContent?.[i];
				}
			}
			return seen.replace(/\s+/g, ' ').trim();
		};
		return all.filter((e) => e.checkVisibility()).map(read);
	});
}
