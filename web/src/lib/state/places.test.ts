/**
 * Regions as a tree, with the sites in them (META-006, META-014, META-015, E.41).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { RegionOut, SiteOut } from '#lib/api/types.ts';
import { insideOf, placeGroups, regionChoices, siteLabel, treeOrder } from './places.ts';

/**
 * A region in use.
 *
 * @param name - Its name, which is also its ID here.
 * @param parent - The region it is inside.
 * @param retired - Retired or not.
 * @returns The region.
 */
function region(name: string, parent: RegionOut | null = null, retired = false): RegionOut {
	const path = parent ? `${parent.path} > ${name}` : name;
	const up = parent && { id: parent.id, name: parent.name, path: parent.path };
	const counts = { sites: 0, regions: 0, version: 1 };
	const owner = { managed_by: 'api' as const, managed_by_source: 'api', editable: true };
	return {
		id: path,
		name,
		code: null,
		path,
		parent: up,
		description: '',
		retired,
		...counts,
		...owner
	};
}

/**
 * A site.
 *
 * @param name - Its name.
 * @param at - Its region.
 * @param retired - Retired or not.
 * @returns The site.
 */
function site(name: string, at: RegionOut | null = null, retired = false): SiteOut {
	const ref = at && { id: at.id, name: at.name, path: at.path };
	const rest = { code: null, time_zone: null, description: '', retired };
	return { id: `${at?.path ?? ''}/${name}`, name, region: ref, ...rest };
}

const AMERICAS = region('Americas');
const CENTRAL = region('Central', AMERICAS);
const NORTH = region('North', CENTRAL);
const EUROPE = region('Europe');
const OLD = region('Old', EUROPE, true);
/** In the API's order: by name, whatever is inside what. */
const REGIONS = [AMERICAS, CENTRAL, EUROPE, NORTH, OLD];

/**
 * The groups in short: the region's path, its depth, and the sites' names.
 *
 * @param showRetired - Whether retired records show.
 * @returns One line per group.
 */
function groups(showRetired: boolean): string[] {
	const sites = [
		site('Dallas', CENTRAL),
		site('Dallas', EUROPE),
		site('Depot'),
		site('Gone', EUROPE, true)
	];
	return placeGroups(REGIONS, sites, showRetired).map(
		(g) => `${g.depth} ${g.region?.path ?? '-'}: ${g.sites.map((s) => s.name).join(', ')}`
	);
}

describe('META-014: the region tree', () => {
	it('lists each region after the one it is inside, with its depth', () => {
		expect(treeOrder(REGIONS).map((n) => `${n.depth} ${n.region.name}`)).toEqual([
			'0 Americas',
			'1 Central',
			'2 North',
			'0 Europe',
			'1 Old'
		]);
	});

	it('puts each site under its region, the empty regions too, and the sites with none last', () => {
		expect(groups(false)).toEqual([
			'0 Americas: ',
			'1 Americas > Central: Dallas',
			'2 Americas > Central > North: ',
			'0 Europe: Dallas',
			'0 -: Depot'
		]);
	});

	it('shows retired regions and sites only on request', () => {
		expect(groups(true).slice(3)).toEqual([
			'0 Europe: Dallas, Gone',
			'1 Europe > Old: ',
			'0 -: Depot'
		]);
	});

	it('is one plain group without regions, and drops no site whose region the list lacks', () => {
		expect(placeGroups([], [site('Dallas')], false)).toEqual([
			{ region: null, depth: 0, sites: [site('Dallas')] }
		]);
		expect(placeGroups([], [], false)).toEqual([]);
		expect(placeGroups([EUROPE], [site('Dallas', CENTRAL)], false).at(-1)?.sites).toHaveLength(1);
	});
});

describe('META-014, E.41 #7: the choice of a region', () => {
	it('never offers a region itself or one inside it as its parent', () => {
		expect([...insideOf(REGIONS, AMERICAS.id)]).toEqual([AMERICAS.id, CENTRAL.id, NORTH.id]);
		const offered = regionChoices(REGIONS, '', insideOf(REGIONS, CENTRAL.id));
		expect(offered.map((c) => c.label)).toEqual(['Americas', 'Europe']);
	});

	it('offers a retired region only where it is the stored one', () => {
		expect(regionChoices(REGIONS, OLD.id).at(-1)?.label).toBe('Europe > Old (retired)');
		expect(regionChoices(REGIONS, '').map((c) => c.label)).not.toContain('Europe > Old (retired)');
	});
});

describe('META-015: two sites of one name', () => {
	it('are told apart by their regions', () => {
		expect(siteLabel(site('Dallas', CENTRAL))).toBe('Dallas (Americas > Central)');
		expect(siteLabel(site('Dallas'))).toBe('Dallas');
	});
});
