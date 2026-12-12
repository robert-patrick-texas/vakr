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
}

/** A region with the sites directly in it; `region` is null for the sites with no region. */
export interface PlaceGroup {
	region: RegionOut | null;
	depth: number;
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
 * Order regions so that each follows the one it is inside.
 *
 * @param regions - Every region, in the API's order, which siblings keep.
 * @returns The regions with their depths.
 */
export function treeOrder(regions: RegionOut[]): RegionNode[] {
	const known = new Set(regions.map((r) => r.id));
	const inside = Map.groupBy(regions, (r) =>
		r.parent && known.has(r.parent.id) ? r.parent.id : ''
	);
	const below = (id: string, depth: number): RegionNode[] =>
		(inside.get(id) ?? []).flatMap((region) => [{ region, depth }, ...below(region.id, depth + 1)]);
	return below('', 0);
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
	const groups: PlaceGroup[] = nodes.map((n) => ({ ...n, sites: placed.get(n.region.id) ?? [] }));
	const apart = placed.get('') ?? [];
	return apart.length > 0 ? [...groups, { region: null, depth: 0, sites: apart }] : groups;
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
	for (const { region } of treeOrder(regions)) {
		if (region.parent && found.has(region.parent.id)) found.add(region.id);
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
