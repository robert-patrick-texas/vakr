/**
 * The catalog choices that list filters offer: regions, sites, tags, groups, collectors
 * (12.3, UI-009, META-014).
 *
 * Call `filterOptions()` while a component initializes; it starts the five
 * cached catalog queries and exposes their names and UUIDs. Until an
 * answer arrives, a list is empty and the filter offers only "Any". A
 * site or region goes by its region's path too, because two may share a name.
 * A retired one stays in the list, marked "(retired)", so a filter, a
 * link, or a dashboard widget that refers to it still shows its name. Only
 * where an admin chooses a site for a device is it left out, because no
 * device may name it (E.37).
 *
 * @example
 * ```ts
 * const options = filterOptions();
 * options.value.sites; // [{ id, name, retired }, ...]
 * ```
 *
 * @packageDocumentation
 */
import { createQuery } from '@tanstack/svelte-query';
import type { FilterOptions } from '#lib/state/filters.ts';
import { siteLabel, treeOrder } from '#lib/state/places.ts';
import { collectorsQuery, labelsQuery, regionsQuery, sitesQuery } from './reads-catalog.ts';

/**
 * Start the catalog queries and expose the filter choices.
 *
 * @returns An object whose `value` is the current choices.
 */
export function filterOptions(): { readonly value: FilterOptions } {
	const regions = createQuery(() => regionsQuery());
	const sites = createQuery(() => sitesQuery());
	const tags = createQuery(() => labelsQuery('tags'));
	const groups = createQuery(() => labelsQuery('groups'));
	const collectors = createQuery(() => ({ ...collectorsQuery(), refetchInterval: false as const }));
	const value = $derived<FilterOptions>({
		regions: treeOrder(regions.data?.items ?? []).map(({ region: r }) => ({
			id: r.id,
			name: r.retired ? `${r.path} (retired)` : r.path
		})),
		sites:
			sites.data?.items.map((s) => ({
				id: s.id,
				name: s.retired ? `${siteLabel(s)} (retired)` : siteLabel(s),
				retired: s.retired
			})) ?? [],
		tags: tags.data?.items.map((t) => ({ id: t.id, name: t.name })) ?? [],
		groups: groups.data?.items.map((g) => ({ id: g.id, name: g.name })) ?? [],
		collectors: collectors.data?.items.map((c) => ({ id: c.id, name: c.position })) ?? []
	});
	return {
		get value() {
			return value;
		}
	};
}
