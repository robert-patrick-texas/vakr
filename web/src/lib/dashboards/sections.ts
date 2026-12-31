/**
 * New sections, and what a section still lacks before it can be saved (UI-004; Appendix E.61 #4,
 * E.63 #9, #10).
 *
 * @example
 * ```ts
 * sectionProblem(emptySection('bands')); // 'choose at least one circuit.'
 * ```
 *
 * @packageDocumentation
 */
import type { DeviceCriteriaIn, InterfaceCriteriaIn, WidgetIn } from '#lib/api/types.ts';
import { KINDS, type Kind } from './kinds.ts';
import { TOGETHER } from './together.ts';

/** Circuits of one stack (E.61). */
export const MOST_CIRCUITS = 4;
/** Interfaces of one sum: the API takes no fewer and no more. */
export const SUMMED = TOGETHER.combined;

/**
 * Empty interface criteria.
 *
 * @returns Criteria that filter nothing yet.
 */
export function noInterfaceFilter(): InterfaceCriteriaIn {
	return { wan_only: false };
}

/** What a kind has beside its frame and its choices. */
const OWN: Partial<Record<Kind, () => object>> = {
	pinned_interfaces: () => ({ interfaces: [], graphs: true }),
	interface_selection: () => ({ criteria: noInterfaceFilter() }),
	device_selection: () => ({ criteria: {} }),
	ranking: () => ({ ranking: 'utilization', criteria: noInterfaceFilter(), window: '15m' }),
	devices: () => ({ per_site: 'all' }),
	bands: () => ({ interfaces: [] }),
	combined: () => ({ interfaces: [] }),
	site_facts: () => ({ site_id: '' }),
	note: () => ({ text: '' })
};

/**
 * A new section of one kind, with the usual choices.
 *
 * @param kind - The kind.
 * @returns The section, as the API takes it.
 */
export function emptySection(kind: Kind): WidgetIn {
	const spec = KINDS[kind];
	const section = {
		kind,
		title: spec.name,
		look: spec.looks?.[0]?.[0] ?? 'standard',
		width: 'full',
		height: 'middle',
		...(spec.collector ? { collector: 'both' } : {}),
		...(spec.devices ? { devices: [] } : {}),
		...(spec.which ? { which: 'wan', interfaces: [] } : {}),
		...(spec.limit ? { limit: spec.limit.usual } : {}),
		...OWN[kind]?.()
	};
	// Each field above comes from the table of kinds, which the API's own table matches.
	return section as unknown as WidgetIn;
}

/**
 * Tell whether a drawing shows the state of each device, and so all devices of each site (E.63 #4).
 *
 * One device for each site would hide the ones that are down behind one that answers.
 *
 * @param look - The drawing.
 * @returns True for squares and for the table with strips.
 */
export const showsStates = (look: string): boolean => look === 'squares' || look === 'strips';

/**
 * What changes with the drawing of a section (E.63 #9).
 *
 * @param kind - The kind of the section.
 * @param look - The new drawing.
 * @returns The fields to set.
 */
export function lookChange(kind: Kind, look: string): object {
	return kind === 'devices' && showsStates(look) ? { look, per_site: 'all' } : { look };
}

/** The choices that only one of the rules for interfaces takes. */
export interface Aside {
	devices?: unknown;
	interfaces?: unknown;
}

/**
 * Change the rule that chooses the interfaces of a section.
 *
 * Interfaces chosen one by one take no selection of devices, and the other rules take no list of interfaces.
 * What the new rule cannot hold is put aside, and a way back brings it again.
 *
 * @param widget - The section.
 * @param which - The new rule.
 * @param aside - What was put aside before.
 * @returns The section, and what is aside now.
 */
export function withWhich(
	widget: WidgetIn,
	which: string,
	aside: Aside
): { widget: WidgetIn; aside: Aside } {
	const now = widget as WidgetIn & { which?: string; devices?: unknown; interfaces?: unknown };
	const one = which === 'chosen';
	if (one === (now.which === 'chosen')) return { widget: { ...now, which } as WidgetIn, aside };
	const next = one
		? { ...now, which, devices: [], interfaces: aside.interfaces ?? [] }
		: { ...now, which, devices: aside.devices ?? [], interfaces: [] };
	return {
		widget: next as WidgetIn,
		aside: one ? { devices: now.devices } : { interfaces: now.interfaces }
	};
}

/**
 * Tell whether criteria filter anything.
 *
 * @param c - Interface or device criteria.
 * @returns True when at least one filter is set.
 */
export function filters(c: InterfaceCriteriaIn | DeviceCriteriaIn): boolean {
	const i = c as InterfaceCriteriaIn;
	const places = c.region_id || c.site_id || c.tag_id || c.group_id;
	return Boolean(places || i.carrier || i.wan_only || i.interest);
}

/**
 * Say what a section still lacks, if anything.
 *
 * @param w - The section.
 * @returns The problem, or null.
 */
export function sectionProblem(w: WidgetIn): string | null {
	if (w.title.trim() === '') return 'give it a title.';
	switch (w.kind) {
		case 'pinned_interfaces':
			return w.interfaces.length === 0 ? 'pin at least one interface.' : null;
		case 'interface_selection':
		case 'device_selection':
			return filters(w.criteria) ? null : 'choose at least one filter.';
		case 'bands':
			return w.interfaces.length === 0 ? 'choose at least one circuit.' : null;
		case 'combined':
			return w.interfaces.length < SUMMED.least ? 'choose at least two interfaces.' : null;
		case 'interface_graphs':
		case 'interface_table':
			return w.which === 'chosen' && (w.interfaces ?? []).length === 0
				? 'choose at least one interface.'
				: null;
		case 'site_facts':
			return w.site_id === '' ? 'choose a site.' : null;
		case 'note':
			return w.text.trim() === '' ? 'write the note.' : null;
		default:
			return null;
	}
}
