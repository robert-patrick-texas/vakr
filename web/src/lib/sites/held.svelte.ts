/**
 * A list, a board or a panel that stays where it is while a person is in it (UI-013; Appendix E.62 #6,
 * #11 and #12).
 *
 * While the pointer is over it, or the keyboard is in it, a refresh changes the values and moves nothing.
 * The new order comes when the person leaves, or asks for it, or makes another choice. `Presence` tells
 * whether a person is there, and `Held` keeps the order.
 *
 * @example
 * ```ts
 * const there = new Presence(); // <div {@attach there.watch}>
 * const list = new Held({ fresh, renewed, same, choice: () => sort }, () => there.inside);
 * ```
 *
 * @packageDocumentation
 */
import { untrack } from 'svelte';

/** A list that moves under a still pointer, when something above it grows, is not left by it. */
const LEFT_MS = 300;

/** Whether the pointer or the keyboard is in a part of the page. */
export class Presence {
	#inside = $state(false);
	#pointer = false;
	#keyboard = false;
	#leaving: ReturnType<typeof setTimeout> | undefined;

	/**
	 * Whether a person is there, or left a moment ago.
	 *
	 * @returns True while the part has to stay as it is.
	 */
	get inside(): boolean {
		return this.#inside;
	}

	/**
	 * Note a change; leaving counts a moment later. The page may be in the middle of a change of its own, which
	 * took away what had the keyboard, so this waits until that is done.
	 */
	#settle(): void {
		clearTimeout(this.#leaving);
		const inside = () => this.#pointer || this.#keyboard;
		if (inside()) queueMicrotask(() => inside() && (this.#inside = true));
		else this.#leaving = setTimeout(() => (this.#inside = false), LEFT_MS);
	}

	/**
	 * Watch the pointer and the keyboard, as an attachment of the part.
	 *
	 * @param part - Its element.
	 * @returns A function that stops it.
	 */
	watch = (part: HTMLElement): (() => void) => {
		const pointer = (inside: boolean) => () => {
			this.#pointer = inside;
			this.#settle();
		};
		const focus = (event: FocusEvent) => {
			this.#keyboard =
				event.type === 'focusin' || part.contains(event.relatedTarget as Node | null);
			this.#settle();
		};
		const on: [string, (event: never) => void][] = [
			['pointerenter', pointer(true)],
			['pointerleave', pointer(false)],
			['focusin', focus],
			['focusout', focus]
		];
		for (const [name, run] of on) part.addEventListener(name, run as EventListener);
		return () => {
			for (const [name, run] of on) part.removeEventListener(name, run as EventListener);
			clearTimeout(this.#leaving);
			this.#pointer = this.#keyboard = this.#inside = false;
		};
	};
}

/** Where a held order comes from. */
export interface HeldParts<T> {
	/** The order of the newest answer. */
	fresh: () => T;
	/** The held order with the values of the newest answer. */
	renewed: (held: T) => T;
	/** Whether two orders show the same things in the same places. */
	same: (a: T, b: T) => boolean;
	/** What a person chose, such as the sort: another choice always counts at once. */
	choice?: () => string;
}

/** An order that is held while a person is in it. */
export class Held<T> {
	readonly #parts: HeldParts<T>;
	#kept = $state.raw<{ choice: string; value: T } | null>(null);

	/**
	 * Build it; call this while a component starts.
	 *
	 * @param parts - Where the order comes from.
	 * @param inside - Whether a person is in it.
	 */
	constructor(parts: HeldParts<T>, inside: () => boolean) {
		this.#parts = parts;
		$effect.pre(() => {
			const choice = this.#choice();
			if (!inside()) this.#kept = null;
			else if (untrack(() => this.#kept?.choice) !== choice)
				this.#kept = { choice, value: untrack(parts.fresh) };
		});
	}

	#choice = (): string => this.#parts.choice?.() ?? '';

	/**
	 * What to show.
	 *
	 * @returns The held order with the newest values, or the newest order.
	 */
	get value(): T {
		const kept = this.#kept;
		return kept?.choice === this.#choice() ? this.#parts.renewed(kept.value) : this.#parts.fresh();
	}

	/**
	 * Whether the newest order differs from the one that is held.
	 *
	 * @returns True while a new order waits.
	 */
	get waits(): boolean {
		return this.#kept !== null && !this.#parts.same(this.value, this.#parts.fresh());
	}

	/** Take the newest order now, and hold that one. */
	renew = (): void => {
		if (this.#kept) this.#kept = { choice: this.#choice(), value: this.#parts.fresh() };
	};
}
