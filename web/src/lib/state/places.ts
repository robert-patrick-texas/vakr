/**
 * Regions as a tree, and the sites in them (META-006, META-014, META-015, E.41).
 *
 * The API lists regions and sites by name. The pages show a region after
 * the one it is inside, and each site under its region. Two sites, or two
 * regions, may share a name in different places, so wherever one stands
 * alone its region's path goes with it.
 *
 * @example
 * ```ts
 * siteLabel(site); // 'Dallas (Americas > Central)'
 * ```
 *
 * @packageDocumentation
 */
import type { RegionOut, SiteOut } from '#lib/api/types.ts';

/** A region and how deep it is: 0 for one with no parent. */
export interface RegionNode {
	region: RegionOut;
	depth: number;
	/** Its parents come round to itself (damaged data), so it stands at the top. */
	loop: boolean;
}

/** A region with the sites directly in it; `region` is null for the sites with no region. */
export interface PlaceGroup {
	region: RegionOut | null;
	depth: number;
	loop: boolean;
	/** Nothing is listed in it. */
	empty: boolean;
	sites: SiteOut[];
}

/** One choice of a select. */
export interface Choice {
	id: string;
	label: string;
}

/**
 * Name a site in one text that no other site shares, as the API does.
 *
 * @param site - The site.
 * @returns Such as `Dallas (Americas > Central)`; the name alone in no region.
 */
export function siteLabel(site: Pick<SiteOut, 'name' | 'region'>): string {
	return site.region ? `${site.name} (${site.region.path})` : site.name;
}

/**
 * Find a region whose parents come round to itself again; only damaged data has one.
 *
 * @param region - A region that no walk from the top reaches.
 * @param byId - Every region by its UUID.
 * @returns A region in the loop.
 */
function inLoop(region: RegionOut, byId: Map<string, RegionOut>): RegionOut {
	const seen = new Set<RegionOut>();
	let at = region;
	while (!seen.has(at)) {
		seen.add(at);
		at = byId.get(at.parent?.id ?? '') ?? at;
	}
	return at;
}

/**
 * Order regions so that each follows the one it is inside.
 *
 * @param regions - Every region, in the API's order, which siblings keep.
 * @returns The regions with their depths; those in a loop last, starting at a marked one.
 */
export function treeOrder(regions: RegionOut[]): RegionNode[] {
	const byId = new Map(regions.map((r) => [r.id, r]));
	const inside = Map.groupBy(regions, (r) => (byId.has(r.parent?.id ?? '') ? r.parent?.id : ''));
	const seen = new Set<string>();
	const walk = (region: RegionOut, depth: number, loop: boolean): RegionNode[] => {
		if (seen.has(region.id)) return [];
		seen.add(region.id);
		const below = (inside.get(region.id) ?? []).flatMap((r) => walk(r, depth + 1, false));
		return [{ region, depth, loop }, ...below];
	};
	const nodes = (inside.get('') ?? []).flatMap((r) => walk(r, 0, false));
	for (const r of regions) if (!seen.has(r.id)) nodes.push(...walk(inLoop(r, byId), 0, true));
	return nodes;
}

/**
 * Group the sites under their regions, for the Sites page.
 *
 * @param regions - Every region.
 * @param sites - Every site.
 * @param showRetired - Whether retired regions and sites show.
 * @returns The regions in tree order, empty ones too, then the sites with no region, if any.
 */
export function placeGroups(
	regions: RegionOut[],
	sites: SiteOut[],
	showRetired: boolean
): PlaceGroup[] {
	const nodes = treeOrder(regions).filter((n) => showRetired || !n.region.retired);
	const listed = new Set(nodes.map((n) => n.region.id));
	// The two lists are read one after the other: a site in a region that is not listed still shows.
	const at = (s: SiteOut) => (s.region && listed.has(s.region.id) ? s.region.id : '');
	const placed = Map.groupBy(
		sites.filter((s) => showRetired || !s.retired),
		at
	);
	const parents = new Set(nodes.map((n) => n.region.parent?.id));
	const groups: PlaceGroup[] = nodes.map((n) => {
		const here = placed.get(n.region.id) ?? [];
		return { ...n, sites: here, empty: here.length === 0 && !parents.has(n.region.id) };
	});
	const apart = placed.get('') ?? [];
	const none = { region: null, depth: 0, loop: false, empty: false, sites: apart };
	return apart.length > 0 ? [...groups, none] : groups;
}

/**
 * Find a region and every region inside it, at any depth.
 *
 * @param regions - Every region.
 * @param id - The region.
 * @returns Their UUIDs.
 */
export function insideOf(regions: RegionOut[], id: string): Set<string> {
	const found = new Set<string>([id]);
	// A set that grows while it is read: each region found brings the ones directly in it.
	for (const at of found) {
		for (const r of regions) if (r.parent?.id === at) found.add(r.id);
	}
	return found;
}

/**
 * The regions that a site or another region can be put in.
 *
 * @param regions - Every region.
 * @param stored - The region chosen now, offered even when it is retired; blank for none.
 * @param without - Regions never offered, such as the one being moved.
 * @returns The choices in tree order, each with its whole path.
 */
export function regionChoices(
	regions: RegionOut[],
	stored: string,
	without: ReadonlySet<string> = new Set()
): Choice[] {
	return treeOrder(regions)
		.filter(({ region: r }) => !without.has(r.id) && (!r.retired || r.id === stored))
		.map(({ region: r }) => ({ id: r.id, label: r.retired ? `${r.path} (retired)` : r.path }));
}
