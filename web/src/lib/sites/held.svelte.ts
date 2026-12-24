/**
 * A list that keeps its order while a person is in it (UI-013; Appendix E.62 #12).
 *
 * While the pointer is over the list, or the keyboard is in it, a refresh changes the values and moves
 * no row. The new order comes when the person leaves, or asks for it, or chooses another order.
 *
 * @example
 * ```ts
 * const list = new HeldList(() => folded(rows, sort, find), () => rows, () => `${sort} ${find}`);
 * ```
 *
 * @packageDocumentation
 */
import { untrack } from 'svelte';
import type { DeviceRow } from '#lib/api/types.ts';
import { refreshed, sameOrder, type DeviceGroup } from './groups.ts';

/** A list that moves under a still pointer, when something above it grows, is not left by it. */
const LEFT_MS = 300;

/** The parts of a site's list, held while a person is in it. */
export class HeldList {
	readonly #fresh: () => DeviceGroup[];
	readonly #rows: () => readonly DeviceRow[];
	readonly #choice: () => string;
	#held = $state.raw<{ choice: string; groups: DeviceGroup[] } | null>(null);
	#pointer = false;
	#keyboard = false;
	#leaving: ReturnType<typeof setTimeout> | undefined;

	/**
	 * Build the list.
	 *
	 * @param fresh - The parts as the newest answer orders them.
	 * @param rows - The devices of the newest answer.
	 * @param choice - What a person chose, such as the order: another choice always counts at once.
	 */
	constructor(fresh: () => DeviceGroup[], rows: () => readonly DeviceRow[], choice: () => string) {
		this.#fresh = fresh;
		this.#rows = rows;
		this.#choice = choice;
	}

	/**
	 * The parts to show.
	 *
	 * @returns The held order with the newest values, or the newest order.
	 */
	get groups(): DeviceGroup[] {
		const held = this.#held;
		return held?.choice === this.#choice() ? refreshed(held.groups, this.#rows()) : this.#fresh();
	}

	/**
	 * Whether the newest order differs from the one that is held.
	 *
	 * @returns True while a new order waits.
	 */
	get waits(): boolean {
		return this.#held !== null && !sameOrder(this.groups, this.#fresh());
	}

	/** Take the newest order now, and hold that one. */
	renew = (): void => {
		this.#held = { choice: this.#choice(), groups: this.#fresh() };
	};

	/** Hold the order, or let it go once neither the pointer nor the keyboard is in the list. */
	#settle(): void {
		clearTimeout(this.#leaving);
		if (!this.#pointer && !this.#keyboard)
			this.#leaving = setTimeout(() => (this.#held = null), LEFT_MS);
		else if (this.#held?.choice !== untrack(this.#choice)) {
			this.#held = untrack(() => ({ choice: this.#choice(), groups: this.groups }));
		}
	}

	/**
	 * Watch the pointer and the keyboard, as an attachment of the list.
	 *
	 * @param list - The list's element.
	 * @returns A function that stops it.
	 */
	watch = (list: HTMLElement): (() => void) => {
		const pointer = (inside: boolean) => () => {
			this.#pointer = inside;
			this.#settle();
		};
		const focus = (event: FocusEvent) => {
			this.#keyboard =
				event.type === 'focusin' || list.contains(event.relatedTarget as Node | null);
			this.#settle();
		};
		const on: [string, (event: never) => void][] = [
			['pointerenter', pointer(true)],
			['pointerleave', pointer(false)],
			['focusin', focus],
			['focusout', focus]
		];
		for (const [name, run] of on) list.addEventListener(name, run as EventListener);
		return () => {
			for (const [name, run] of on) list.removeEventListener(name, run as EventListener);
			clearTimeout(this.#leaving);
			this.#pointer = this.#keyboard = false;
			this.#held = null;
		};
	};
}
