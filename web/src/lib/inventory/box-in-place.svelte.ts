/**
 * A value that is changed where it stands: what its box holds, saves, and takes back (UI-011, DB-003,
 * SEC-006; Appendix E.62 #23 to #25).
 *
 * The box belongs to the record that it was opened on, for good. The page may show another record in the
 * meantime: the text still goes to the first one, and so does its Undo. A box that is taken away never
 * saves. `leaving.svelte.ts` asks it before a person leaves.
 *
 * @example
 * ```ts
 * const box = new BoxInPlace({ name: () => 'Comment', focus });
 * await box.begin(target); // opens it on the newest value of that record
 * ```
 *
 * @packageDocumentation
 */
import { announce } from '#lib/a11y/announce.svelte.ts';
import { ApiFailure } from '#lib/api/errors.ts';
import type { OpenBox } from '#lib/state/leaving.svelte.ts';
import { refusalOf } from './edit-forms.ts';

/** One value of a record, and the version of the record. */
export interface Versioned {
	value: string;
	version: number;
}

/** One value of one record, with its own way to vakr and back. */
export interface Target {
	/** The record's UUID. */
	id: string;
	/** Whose value it is, for a screen reader. */
	of: string;
	/** The newest value that the page has read. */
	record: Versioned;
	save: (value: string, version: number) => Promise<Versioned>;
	/** Reads the record again. */
	read: () => Promise<Versioned>;
}

/** What the box needs of the page. */
export interface BoxParts {
	/** What the value is, such as `Comment`. */
	name: () => string;
	/** Puts the keyboard in the box, or on the value that opens it. */
	focus: (where: 'box' | 'value') => Promise<void>;
}

/** The state of one box. */
export class BoxInPlace implements OpenBox {
	readonly #parts: BoxParts;
	open = $state(false);
	text = $state('');
	/** Why the text was not saved. */
	refused = $state<string | null>(null);
	/** What the last save or Undo came to. */
	said = $state<string | null>(null);
	/** The record that the box was opened on. */
	target = $state.raw<Target | null>(null);
	/** The change that Undo takes back. */
	before = $state.raw<Versioned | null>(null);
	#sending = $state(false);
	/** The value that the typed text is based on. */
	#base = $state.raw<Versioned>({ value: '', version: 0 });
	/** What was refused or given up: leaving the box does not send it again. */
	#sent: string | null = null;
	#out: Promise<boolean> | null = null;
	#gone = false;

	/**
	 * Build a closed box.
	 *
	 * @param parts - What it needs of the page.
	 */
	constructor(parts: BoxParts) {
		this.#parts = parts;
	}

	/**
	 * The record that the box was opened on.
	 *
	 * @returns Its UUID.
	 */
	record = (): string | null => this.target?.id ?? null;

	/**
	 * Whether a save is on its way.
	 *
	 * @returns True until vakr answers.
	 */
	busy = (): boolean => this.#sending;

	/**
	 * Whether the box holds a text that vakr has not confirmed.
	 *
	 * @returns True from the first letter that differs, until it is saved or put back.
	 */
	unsaved = (): boolean => this.open && this.text.trim() !== this.#base.value;

	/**
	 * Give the text up: it is not sent any more. The box closes, because the page may stay, such as after Back
	 * to the range before (E.77 #6), and nothing would guard the text there.
	 */
	drop = (): void => {
		this.#sent = this.text.trim();
		void this.close(true);
	};

	/** The page took the box away: nothing is saved from now on. */
	remove = (): void => {
		this.#gone = true;
	};

	/**
	 * Open the box on the newest value of a record.
	 *
	 * @param target - The record; the box stays with it.
	 */
	async begin(target: Target): Promise<void> {
		this.target = target;
		this.#base = target.record;
		this.text = target.record.value;
		this.refused = this.said = this.before = this.#sent = null;
		this.open = true;
		await this.#parts.focus('box');
	}

	/**
	 * Close the box.
	 *
	 * @param byKey - Put the keyboard back on the value.
	 */
	async close(byKey: boolean): Promise<void> {
		this.open = false;
		this.refused = null;
		if (byKey) await this.#parts.focus('value');
	}

	/**
	 * Save what was typed, because the person left the box or the page.
	 *
	 * @returns True when nothing of it would be lost.
	 */
	settle = (): Promise<boolean> => this.commit(false);

	/**
	 * Save what was typed. A second call waits for the save that is on its way.
	 *
	 * @param byKey - The person pressed Enter, so the keyboard stays here, and a refused text is sent again.
	 * @returns True when nothing of it would be lost.
	 */
	commit(byKey: boolean): Promise<boolean> {
		if (this.#out) return this.#out;
		if (!this.open) return Promise.resolve(true);
		const value = this.text.trim();
		if (!this.unsaved()) return this.close(byKey).then(() => true);
		if (this.#gone || (!byKey && value === this.#sent)) return Promise.resolve(false);
		this.#out = this.#send(value, byKey).finally(() => (this.#out = null));
		return this.#out;
	}

	/**
	 * Send a value to the record of this box.
	 *
	 * @param value - The value.
	 * @param byKey - The keyboard stays here.
	 * @returns True when it is saved.
	 */
	async #send(value: string, byKey: boolean): Promise<boolean> {
		const { target } = this;
		if (!target) return false;
		const from = this.#base;
		this.#sending = true;
		this.#sent = value;
		try {
			const now = await target.save(value, from.version);
			this.before = { value: from.value, version: now.version };
			this.said = `${this.#parts.name()} saved.`;
			announce(this.said);
			await this.close(byKey);
			return true;
		} catch (error) {
			await this.#explain(error, target);
			if (byKey) await this.#parts.focus('box');
			return false;
		} finally {
			this.#sending = false;
		}
	}

	/**
	 * Say why the value was not saved. After somebody else's change, read theirs, so that the next Enter
	 * saves over it by choice.
	 *
	 * @param error - What the request threw.
	 * @param target - The record.
	 */
	async #explain(error: unknown, target: Target): Promise<void> {
		const refusal = refusalOf(error, 'record');
		if (error instanceof ApiFailure && refusal.conflict) {
			try {
				this.#base = await target.read();
				this.refused = `Somebody else changed this record since you began. ${this.#parts.name()} is "${this.#base.value || 'empty'}" now. Enter saves yours in its place, Escape leaves theirs.`;
			} catch {
				this.refused =
					'Somebody else changed this record since you began, and it could not be read again.';
			}
		} else {
			const reasons = [refusal.summary, ...Object.values(refusal.fields)];
			this.refused = reasons.filter((r, i) => reasons.indexOf(r) === i).join(' ');
		}
		announce(`Not saved. ${this.refused}`);
	}

	/** Put the value of before back, on the version that the save gave. A refusal shows theirs. */
	takeBack = async (): Promise<void> => {
		const { before, target } = this;
		if (!before || !target) return;
		this.#sending = true;
		try {
			await target.save(before.value, before.version);
			this.said = 'The change is undone.';
		} catch (error) {
			const refusal = refusalOf(error, 'record');
			this.said = `Not undone. ${refusal.summary}`;
			if (refusal.conflict) {
				// The page shows their value from now on, and not the one that is gone.
				const theirs = await target.read().catch(() => null);
				if (theirs)
					this.said = 'Not undone. Somebody else changed this record since. This is their value.';
			}
		} finally {
			this.before = null;
			this.#sending = false;
		}
		announce(this.said ?? '');
		await this.#parts.focus('value');
	};
}
