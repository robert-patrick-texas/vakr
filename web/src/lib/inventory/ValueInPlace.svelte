<!--
@component
A value that is changed where it stands (UI-011, DB-003, SEC-006; Appendix E.62 #23 to #25).

A press on the value opens a box. Enter saves, and so does leaving the box; Shift and Enter add a line, and
Escape leaves the value as it was. A value that was not changed sends nothing. After a save the page says so,
with **Undo**. A refusal stays at the value, with the reason and the text that was typed. When somebody else
changed the record in the meantime, their value is shown and Enter saves over it. A person who goes on to
another page is held until the text is saved, and may leave without it. `BoxInPlace` has the rules.

`target` is one value of one record. Where the person may not write, the value is plain text.

Example: `<ValueInPlace name="Comment" of="core1" {target} editable />`
-->
<script lang="ts">
	import { onDestroy, tick, type Snippet } from 'svelte';
	import { holdFor, leaveNow, leaving } from '#lib/state/leaving.svelte.ts';
	import { BoxInPlace, type Target } from './box-in-place.svelte.ts';

	/** How long a page waits before it says that vakr has not answered (E.62). */
	const NO_ANSWER_MS = 4000;

	interface Props {
		/** What the value is, such as `Comment`. */
		name: string;
		/** Whose it is, for a screen reader. */
		of: string;
		/** The value with its record; null while it is not read, and the value then can't be changed. */
		target: Target | null;
		/** Whether this person may change it. */
		editable: boolean;
		/** The value as the page draws it, such as tags that are links; the text itself when left out. */
		children?: Snippet;
		/** Under the box, such as how to write several names. */
		hint?: string;
	}

	const { name, of, target, editable, children, hint }: Props = $props();
	const id = $props.id();
	let root: HTMLSpanElement | null = $state(null);
	let area: HTMLTextAreaElement | null = $state(null);
	let button: HTMLButtonElement | null = $state(null);
	/** The button that leaves the page without the text. */
	let way: HTMLButtonElement | null = $state(null);
	const box = new BoxInPlace({ name: () => name, focus });
	const shown = $derived(target?.record.value ?? '');
	/** What was said of another record does not stand at this one. */
	const said = $derived(box.said !== null && box.target?.id === target?.id ? box.said : null);
	const held = $derived(box.unsaved() ? leaving.held : 'no');
	let late = $state(false);

	/**
	 * Put the keyboard in the box, or on the value.
	 *
	 * @param where - Which of the two.
	 */
	async function focus(where: 'box' | 'value'): Promise<void> {
		await tick();
		if (where === 'value') return button?.focus();
		area?.focus();
		if (!box.refused) area?.select();
	}

	onDestroy(box.remove);
	$effect(() => {
		if (box.open) return holdFor(box);
	});
	$effect(() => {
		if (held === 'stayed') area?.focus();
		if (held !== 'asking') return;
		const timer = setTimeout(() => (late = true), NO_ANSWER_MS);
		return () => {
			clearTimeout(timer);
			late = false;
		};
	});

	/**
	 * Save once the keyboard has left the box and its buttons.
	 *
	 * @param event - Where the keyboard went.
	 */
	function left(event: FocusEvent): void {
		// The button that opened the box is gone by now, and took the keyboard with it: that is no leaving.
		const { target: from, relatedTarget: to } = event;
		if (!box.open || (from !== area && from !== way) || root?.contains(to as Node | null)) return;
		// Once the browser is done: a box that the page takes away is out of it by then, and never saves.
		// Where another window took the keyboard, the box still has the page's: nobody left it.
		queueMicrotask(() => {
			if (root?.isConnected && !root.contains(document.activeElement)) void box.settle();
		});
	}

	/**
	 * The keys of the box.
	 *
	 * @param event - The key.
	 */
	function keys(event: KeyboardEvent): void {
		if (event.key === 'Escape') {
			event.preventDefault();
			void box.close(true);
		} else if (event.key === 'Enter' && !event.shiftKey) {
			event.preventDefault();
			void box.commit(true);
		}
	}
</script>

<span
	class="in-place"
	data-value={name}
	data-open={box.open || undefined}
	bind:this={root}
	onfocusout={left}
>
	{#if box.open}
		<textarea
			rows={Math.min(4, box.text.split('\n').length)}
			maxlength="4096"
			aria-label="{name} of {box.target?.of}"
			aria-describedby={box.refused ? `${id}-why` : `${id}-hint`}
			aria-invalid={box.refused !== null}
			readonly={box.busy()}
			bind:value={box.text}
			bind:this={area}
			onkeydown={keys}></textarea>
		{#if box.refused}
			<span id="{id}-why" class="why t-message t-error" data-testid="value-refused">
				<b>Not saved.</b>
				{box.refused}
			</span>
		{:else}
			<span id="{id}-hint" class="muted hint">
				{hint ? `${hint} ` : ''}Enter saves, Escape cancels.
			</span>
		{/if}
		<span role="status" class="waits" data-testid="page-waits">
			{#if held === 'asking'}
				{late ? 'vakr has not answered yet. The text may not be saved.' : 'Saving…'}
			{:else if held === 'stayed'}
				This page stays open: the text is not saved.
			{/if}
		</span>
		{#if held === 'stayed' || late}
			<!-- The keyboard stays in the box: a press here is not a way of leaving it. -->
			<button
				type="button"
				bind:this={way}
				onpointerdown={(e) => e.preventDefault()}
				onclick={leaveNow}
			>
				{held === 'stayed' ? 'Leave without saving' : 'Leave now'}
			</button>
		{/if}
	{:else}
		{@render children?.()}
		{#if editable && target}
			<button
				type="button"
				class="value"
				aria-label="Change {name.toLowerCase()} of {of}{children ? '' : `: ${shown || 'none'}`}"
				title={children ? null : shown || null}
				bind:this={button}
				onclick={() => void box.begin(target)}
			>
				{#if !children}<span class="text">{shown || '—'}</span>{/if}
				<span class="pen" aria-hidden="true">✎</span>
			</button>
		{:else if !children}
			<span title={shown || null}>{shown || '—'}</span>
		{/if}
		{#if said}
			<span class="said" data-testid="value-saved">
				{said}
				{#if box.before}
					<button
						type="button"
						class="undo"
						disabled={box.busy()}
						onclick={() => void box.takeBack()}
					>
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
	.hint,
	.waits {
		margin-left: 0.4rem;
		font-size: 0.9em;
	}
	.waits {
		white-space: normal;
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
