/**
 * The ticked rows of a list, from any page of it (META-009, META-013, E.55 #16, E.59 #11, E.81).
 *
 * The ticks stay with their entry in the browser's history. So Back from the graph of the rows, or from the page
 * of one of them, finds them as they were, and one more can join.
 *
 * @example
 * ```ts
 * const ticks = new Ticks(); // while the page of the list initialises
 * ticks.set([[row.device_id, row.name]], true, box);
 * ticks.selected; // ['0190…']
 * ```
 *
 * @packageDocumentation
 */
import { snapshot } from '$app/navigation';
import { holdInPlace } from '#lib/a11y/hold.ts';
import { session } from '#lib/api/session.svelte.ts';

/** The ticks as an entry of the history keeps them. */
interface Kept {
	/** The name of the person who made them. */
	of: string | undefined;
	/** The UUID and the name of each ticked row. */
	rows: [id: string, name: string][];
}

/** The ticks of one list. */
export class Ticks {
	/** The UUIDs of the ticked rows, in the order in which they were ticked. */
	selected = $state.raw<string[]>([]);
	/** Whether a row was ever ticked: from then on the panel stays (E.55 #16). */
	used = $state(false);
	/** The names of the rows that were ticked, by UUID: a ticked row can be out of sight. */
	readonly labels: Record<string, string> = {};

	/** Whether the list was asked for its kept ticks: only the first time counts. */
	#asked = false;

	/**
	 * Take the ticks back that this entry of the history had, in a list that was just opened.
	 *
	 * Back between two addresses of one list, such as from all devices to those of a site, leaves the list on the
	 * screen. There the ticks and the open panel stay as they are: an older choice must not take their place. The
	 * ticks of another person are not taken either.
	 */
	constructor() {
		snapshot({
			id: 'ticks',
			capture: (): Kept => ({
				of: session.info?.name,
				rows: this.selected.map((id) => [id, this.labels[id] ?? id])
			}),
			restore: ({ of, rows }: Kept) => {
				const first = !this.#asked;
				this.#asked = true;
				if (!first || this.used || of !== session.info?.name) return;
				Object.assign(this.labels, Object.fromEntries(rows));
				this.selected = rows.map(([id]) => id);
				this.used = rows.length > 0;
			}
		});
	}

	/**
	 * Tick or clear rows. The panel that the first tick opens moves no row away.
	 *
	 * @param rows - The UUID and the name of each row.
	 * @param on - Ticked or not.
	 * @param box - The box that changed: a browser may give a clicked box no focus.
	 */
	set(rows: (readonly [id: string, name: string])[], on: boolean, box: HTMLInputElement): void {
		Object.assign(this.labels, Object.fromEntries(rows));
		const ids = rows.map(([id]) => id);
		void holdInPlace(box, () => {
			this.used = true;
			const others = this.selected.filter((s) => !ids.includes(s));
			this.selected = on ? [...others, ...ids] : others;
		});
	}

	/** Clear every tick. */
	readonly clear = (): void => {
		this.selected = [];
	};
}
