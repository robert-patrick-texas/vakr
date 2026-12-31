/**
 * The model of the page editor: drafts, bounds, order, and pinning (UI-004, E.31, E.63 #9).
 *
 * A draft is the API's own body shape, so what the editor saves is what it
 * shows. `problems` mirrors the bounds the API enforces, so the editor
 * can say what is missing before saving; the API checks everything again,
 * including that every pinned interface and filter target exists.
 * `moveTo` puts a pinned interface at the place its number box says: the
 * list's order is the order the section shows (E.49 #17).
 * `pinInto` adds one interface to a page for the interface page's
 * "Pin to dashboard": into the first section of pinned interfaces with room, else a new
 * one.
 *
 * @example
 * ```ts
 * const draft = newDraft();
 * draft.widgets.push(emptySection('bands'));
 * problems(draft); // ['Give the page a name.', 'Section 1 (Stacked bands): choose at least …']
 * ```
 *
 * @packageDocumentation
 */
import type { DashboardCreate, DashboardOut, DashboardPatch, WidgetIn } from '#lib/api/types.ts';
import { KINDS, kindName } from './kinds.ts';
import { emptySection, sectionProblem } from './sections.ts';
import type { Together } from './together.ts';

/** Appendix E.31 and E.61 bounds, as the API enforces them. */
export const LIMITS = {
	name: 80,
	description: 500,
	title: 80,
	widgets: 24,
	rankings: 2,
	pinned: 50,
	selectionRows: 100,
	rankingRows: 25,
	refreshMin: 15,
	refreshMax: 3600
} as const;

/** Refresh choices offered by the editor, seconds. */
export const REFRESH_CHOICES = [15, 30, 60, 120, 300, 600, 1800, 3600] as const;

/** What the editor holds: the create body with every field present. */
export interface Draft {
	name: string;
	description: string;
	refresh_s: number;
	widgets: WidgetIn[];
	about: DashboardOut['about'];
}

/**
 * A new, empty page.
 *
 * @param about - A set of devices, or any device.
 * @returns The draft.
 */
export function newDraft(about: DashboardOut['about'] = 'set'): Draft {
	return { name: '', description: '', refresh_s: 60, widgets: [], about };
}

/**
 * A new page with one section: what a reader ticked in a list (E.81).
 *
 * @param kind - The kind of the section.
 * @param ids - The UUIDs of the devices or the interfaces.
 * @returns The draft, without a name.
 */
export function draftWith(kind: Together, ids: readonly string[]): Draft {
	const chosen =
		kind === 'combined'
			? { interfaces: [...ids] }
			: { devices: ids.map((id) => ({ by: 'device', id, without: false })) };
	return { ...newDraft(), widgets: [{ ...emptySection(kind), ...chosen } as WidgetIn] };
}

/**
 * Start editing a stored dashboard.
 *
 * @param d - The definition.
 * @returns A draft holding a deep copy of it.
 */
export function fromDefinition(d: DashboardOut): Draft {
	const widgets = JSON.parse(JSON.stringify(d.widgets)) as WidgetIn[];
	const { name, description, refresh_s, about } = d;
	return { name, description, refresh_s, widgets, about };
}

/**
 * List what must change before the draft can be saved.
 *
 * @param d - The draft.
 * @returns One sentence per problem; empty when it can be saved.
 */
export function problems(d: Draft): string[] {
	const found: string[] = [];
	if (d.name.trim() === '') found.push('Give the page a name.');
	if (d.widgets.length > LIMITS.widgets) found.push(`At most ${LIMITS.widgets} sections.`);
	if (d.widgets.filter((w) => w.kind === 'ranking').length > LIMITS.rankings) {
		found.push(`At most ${LIMITS.rankings} rankings.`);
	}
	d.widgets.forEach((w, n) => {
		const problem =
			d.about === 'set' && KINDS[w.kind].oneDevice
				? 'only a page for any device can hold it.'
				: sectionProblem(w);
		if (problem) found.push(`Section ${n + 1} (${w.title.trim() || kindName(w.kind)}): ${problem}`);
	});
	return found;
}

/**
 * The create body of a draft, names trimmed.
 *
 * @param d - The draft.
 * @returns `POST /api/v1/dashboards` body.
 */
export function toCreate(d: Draft): DashboardCreate {
	const widgets = d.widgets.map((w) => ({ ...w, title: w.title.trim() }));
	return {
		name: d.name.trim(),
		description: d.description.trim(),
		refresh_s: d.refresh_s,
		widgets,
		about: d.about
	};
}

/**
 * The patch body of a draft: everything, based on the version the editor loaded.
 *
 * @param d - The draft.
 * @param version - The definition's version when the editor opened it (DB-003).
 * @returns `PATCH /api/v1/dashboards/{uuid}` body.
 */
export function toPatch(d: Draft, version: number): DashboardPatch {
	return { version, ...toCreate(d) };
}

/**
 * Move one item of a list up or down.
 *
 * @param list - The list.
 * @param index - The item.
 * @param delta - -1 for up, +1 for down.
 * @returns A new list; the same order when the move would leave the list.
 */
export function move<T>(list: readonly T[], index: number, delta: number): T[] {
	const to = index + delta;
	const out = [...list];
	if (to < 0 || to >= list.length || index < 0 || index >= list.length) return out;
	const [item] = out.splice(index, 1) as [T];
	out.splice(to, 0, item);
	return out;
}

/**
 * Move one item of a list to a place given by number, for the pinned list's number boxes (E.49 #17).
 *
 * @param list - The list.
 * @param index - The item.
 * @param place - Its new place, counting from 1; a place past either end means that end.
 * @returns A new list; the same order when the place is not a whole number.
 */
export function moveTo<T>(list: readonly T[], index: number, place: number): T[] {
	if (!Number.isInteger(place)) return [...list];
	const to = Math.min(Math.max(place, 1), list.length) - 1;
	return move(list, index, to - index);
}

/**
 * Add an interface to a dashboard, for "Pin to dashboard" on the interface page.
 *
 * @param d - The definition as stored now.
 * @param interfaceId - The interface to pin.
 * @returns The patch to send, or why it cannot be pinned there.
 */
export function pinInto(
	d: DashboardOut,
	interfaceId: string
): { body: DashboardPatch } | { error: string } {
	const widgets = JSON.parse(JSON.stringify(d.widgets)) as WidgetIn[];
	const pinned = widgets.filter((w) => w.kind === 'pinned_interfaces');
	if (pinned.some((w) => w.interfaces.includes(interfaceId))) {
		return { error: `It is already pinned on ${d.name}.` };
	}
	const room = pinned.find((w) => w.interfaces.length < LIMITS.pinned);
	if (room) room.interfaces.push(interfaceId);
	else if (widgets.length < LIMITS.widgets) {
		widgets.push({ ...emptySection('pinned_interfaces'), interfaces: [interfaceId] } as WidgetIn);
	} else {
		return { error: `${d.name} has no room: ${LIMITS.widgets} sections, every pinned one full.` };
	}
	return { body: { version: d.version, widgets } };
}
