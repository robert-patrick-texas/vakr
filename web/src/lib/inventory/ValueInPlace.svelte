<!--
@component
A value that is changed where it stands (UI-011, DB-003, SEC-006; Appendix E.62 #23 to #25).

A press on the value opens a box. Enter saves, and so does leaving the box; Shift and Enter add a line, and
Escape leaves the value as it was. A value that was not changed sends nothing. After a save the page says so,
with **Undo**. A refusal stays at the value, with the reason and the text that was typed. When somebody else
changed the record in the meantime, their value is shown and Enter saves over it.

`save` sends the text with the version that it is based on, and answers with the record as it is stored.
Where the person may not write, the value is plain text.

Example: `<ValueInPlace name="Comment" of="core1" value={r.comment} version={r.version} {save} {read} />`
-->
<script lang="ts" module>
	/** One value of a record, and the version of the record. */
	export interface Versioned {
		value: string;
		version: number;
	}
</script>

<script lang="ts">
	import { tick, type Snippet } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { ApiFailure } from '#lib/api/errors.ts';
	import { guardUnsaved } from '#lib/state/unsaved.ts';
	import { refusalOf } from './edit-forms.ts';

	interface Props {
		/** What the value is, such as `Comment`. */
		name: string;
		/** Whose it is, for a screen reader. */
		of: string;
		/** The newest record; null while it is not read, and the value then can't be changed. */
		record: Versioned | null;
		/** Whether this person may change it. */
		editable: boolean;
		save: (value: string, version: number) => Promise<Versioned>;
		/** Reads the record again. */
		read: () => Promise<Versioned>;
		/** The value as the page draws it, such as tags that are links; the text itself when left out. */
		children?: Snippet;
		/** Under the box, such as how to write several names. */
		hint?: string;
	}

	const { name, of, record, editable, save, read, children, hint }: Props = $props();
	const id = $props.id();
	let open = $state(false);
	let text = $state('');
	let busy = $state(false);
	/** The record that the typed text is based on. */
	let base: Versioned = { value: '', version: 0 };
	let refused = $state<string | null>(null);
	/** What was refused: leaving the box does not send the same again. */
	let sent: string | null = null;
	let said = $state<string | null>(null);
	let before = $state.raw<Versioned | null>(null);
	let box: HTMLTextAreaElement | null = $state(null);
	let button: HTMLButtonElement | null = $state(null);
	guardUnsaved(() => open && refused !== null && text.trim() !== base.value);

	/** Open the box on the newest value. */
	async function begin(): Promise<void> {
		if (!record) return;
		base = record;
		text = record.value;
		refused = said = sent = null;
		open = true;
		await tick();
		box?.focus();
		box?.select();
	}

	/**
	 * Close the box.
	 *
	 * @param keyboard - Put the keyboard back on the value.
	 */
	async function close(keyboard: boolean): Promise<void> {
		open = false;
		refused = null;
		await tick();
		if (keyboard) button?.focus();
	}

	/**
	 * Say why the value was not saved. After somebody else's change, read theirs, so that the next Enter
	 * saves over it by choice.
	 *
	 * @param error - What the request threw.
	 */
	async function explain(error: unknown): Promise<void> {
		const refusal = refusalOf(error, 'record');
		if (error instanceof ApiFailure && refusal.conflict) {
			try {
				base = await read();
				refused = `Somebody else changed this record since you began. ${name} is "${base.value || 'empty'}" now. Enter saves yours in its place, Escape leaves theirs.`;
			} catch {
				refused =
					'Somebody else changed this record since you began, and it could not be read again.';
			}
		} else {
			refused = [...new Set([refusal.summary, ...Object.values(refusal.fields)])].join(' ');
		}
		announce(`Not saved. ${refused}`);
	}

	/**
	 * Save what was typed.
	 *
	 * @param keyboard - The person pressed Enter, so the keyboard stays here.
	 */
	async function commit(keyboard: boolean): Promise<void> {
		const value = text.trim();
		if (busy || !open || (!keyboard && value === sent)) return;
		if (value === base.value) return close(keyboard);
		busy = true;
		sent = value;
		try {
			const from = base;
			const now = await save(value, base.version);
			before = { value: from.value, version: now.version };
			said = `${name} saved.`;
			announce(said);
			await close(keyboard);
		} catch (error) {
			await explain(error);
			if (keyboard) box?.focus();
		} finally {
			busy = false;
		}
	}

	/** Put the value of before back, on the version that the save gave. */
	async function takeBack(): Promise<void> {
		if (!before) return;
		busy = true;
		try {
			await save(before.value, before.version);
			said = 'The change is undone.';
			announce(said);
		} catch (error) {
			said = `Not undone. ${refusalOf(error, 'record').summary}`;
			announce(said);
		} finally {
			before = null;
			busy = false;
			button?.focus();
		}
	}

	/**
	 * The keys of the box.
	 *
	 * @param event - The key.
	 */
	function keys(event: KeyboardEvent): void {
		if (event.key === 'Escape') {
			event.preventDefault();
			void close(true);
		} else if (event.key === 'Enter' && !event.shiftKey) {
			event.preventDefault();
			void commit(true);
		}
	}
</script>

<span class="in-place" data-value={name} data-open={open || undefined}>
	{#if open}
		<textarea
			rows={Math.min(4, text.split('\n').length)}
			maxlength="4096"
			aria-label="{name} of {of}"
			aria-describedby={refused ? `${id}-why` : `${id}-hint`}
			aria-invalid={refused !== null}
			readonly={busy}
			bind:value={text}
			bind:this={box}
			onkeydown={keys}
			onblur={() => {
				// Another window took the keyboard, and the box still has the page's: nobody left it.
				if (document.activeElement !== box) void commit(false);
			}}></textarea>
		{#if refused}
			<span id="{id}-why" class="why t-message t-error" data-testid="value-refused">
				<b>Not saved.</b>
				{refused}
			</span>
		{:else}
			<span id="{id}-hint" class="muted hint">
				{hint ? `${hint} ` : ''}Enter saves, Escape cancels.
			</span>
		{/if}
	{:else}
		{@render children?.()}
		{#if editable && record}
			<button
				type="button"
				class="value"
				aria-label="Change {name.toLowerCase()} of {of}{children
					? ''
					: `: ${record.value || 'none'}`}"
				title={children ? null : record.value || null}
				bind:this={button}
				onclick={() => void begin()}
			>
				{#if !children}<span class="text">{record.value || '—'}</span>{/if}
				<span class="pen" aria-hidden="true">✎</span>
			</button>
		{:else if !children}
			<span title={record?.value || null}>{record?.value || '—'}</span>
		{/if}
		{#if said}
			<span class="said" data-testid="value-saved">
				{said}
				{#if before}
					<button type="button" class="undo" disabled={busy} onclick={() => void takeBack()}>
						Undo
					</button>
				{/if}
			</span>
		{/if}
	{/if}
</span>

<style>
	.in-place {
		min-width: 0;
	}
	textarea {
		width: min(32rem, 70vw);
		padding: 0.1rem 0.4rem;
		vertical-align: middle;
		resize: vertical;
	}
	.value {
		max-width: 100%;
		min-width: 24px;
		min-height: 24px;
		/* The button is a little higher than a line of text: it does not push the line apart. */
		margin: -2px 0;
		padding: 0 0.2rem;
		overflow: hidden;
		border: 0;
		background: none;
		color: inherit;
		text-align: left;
		text-overflow: ellipsis;
		vertical-align: bottom;
		white-space: nowrap;
	}
	.pen {
		color: var(--ink-muted);
	}
	.value:is(:hover, :focus-visible) .text {
		text-decoration: underline dotted;
	}
	/* Inside the line's edge, which would cut an outline around it. */
	.value:focus-visible {
		outline-offset: -2px;
	}
	.why {
		display: inline-block;
		max-width: 60rem;
		margin-left: 0.4rem;
		padding: 0.1rem 0.5rem;
		white-space: normal;
	}
	.hint {
		margin-left: 0.4rem;
		font-size: 0.9em;
	}
	.said {
		margin-left: 0.4rem;
		color: var(--ink-good);
	}
	.undo {
		min-height: 24px;
		padding: 0 0.5rem;
	}
</style>
