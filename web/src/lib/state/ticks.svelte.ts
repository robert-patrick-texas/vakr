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

/** The ticks of one list. */
export class Ticks {
	/** The UUIDs of the ticked rows, in the order in which they were ticked. */
	selected = $state.raw<string[]>([]);
	/** Whether a row was ever ticked: from then on the panel stays (E.55 #16). */
	used = $state(false);
	/** The names of the rows that were ticked, by UUID: a ticked row can be out of sight. */
	readonly labels: Record<string, string> = {};

	/** Take the ticks back that this entry of the history had. */
	constructor() {
		snapshot({
			id: 'ticks',
			capture: () => this.selected.map((id) => [id, this.labels[id] ?? id]),
			restore: (kept: string[][]) => {
				Object.assign(this.labels, Object.fromEntries(kept));
				this.selected = kept.map(([id = '']) => id);
				this.used = kept.length > 0;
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
