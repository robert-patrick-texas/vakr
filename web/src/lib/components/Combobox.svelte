<!--
@component
A box that finds and picks: a person types, and the choices that fit stand under it (12.8, UI-011,
WEB-T08; Appendix E.63 #9).

The arrow keys go through the choices, Enter picks one, and Escape closes the list. A pointer picks
as well. Leaving the box never picks anything. After a pick the box is empty again, for the next one.

Only the choices that answer the typed text are offered: `answered` says which text that is. An Enter that comes
before them waits for them, and any other key takes it back.

Example: `<Combobox label="Add devices" {options} answered={term} onType={find} onPick={add} />`
-->
<script lang="ts" module>
	/** One choice. */
	export interface Option {
		key: string;
		label: string;
		/** A few words after the label, such as how many devices it covers. */
		note?: string;
	}
</script>

<script lang="ts">
	interface Props {
		label: string;
		/** The label stands beside the box; else only a screen reader hears it. */
		visible?: boolean;
		placeholder?: string;
		options: readonly Option[];
		/** The text that the options answer; null while the answer is on its way. */
		answered: string | null;
		/** Said while nothing fits what a person typed. */
		none?: string;
		disabled?: boolean;
		/** Hears the text, a moment after the last key. */
		onType: (text: string) => void;
		onPick: (key: string) => void;
	}

	const {
		label,
		visible = false,
		placeholder = '',
		options: offered,
		answered,
		none = 'Nothing fits.',
		disabled = false,
		onType,
		onPick
	}: Props = $props();
	/** Pause after the last key, in milliseconds. */
	const PAUSE = 200;
	const id = $props.id();
	let input: HTMLInputElement;
	let text = $state('');
	let open = $state(false);
	let at = $state(0);
	let timer: ReturnType<typeof setTimeout> | undefined;
	/** Enter came before the choices. */
	let wanted = $state(false);
	const ready = $derived(answered === text.trim());
	const options = $derived(ready ? offered : []);
	const active = $derived(Math.min(at, Math.max(0, options.length - 1)));

	$effect(() => {
		if (!wanted || !ready) return;
		wanted = false;
		pick(options[active]);
	});

	/**
	 * Take a choice, and empty the box.
	 *
	 * @param option - The choice.
	 */
	function pick(option: Option | undefined): void {
		if (!option) return;
		clearTimeout(timer);
		wanted = false;
		text = '';
		open = false;
		// The owner looks the choice up among the options, which go with the text.
		onPick(option.key);
		onType('');
		input.focus();
	}

	/**
	 * Follow the keys.
	 *
	 * @param event - The key.
	 */
	function key(event: KeyboardEvent): void {
		if (event.key !== 'Enter') wanted = false;
		if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
			event.preventDefault();
			if (!open) open = true;
			else {
				const by = event.key === 'ArrowDown' ? 1 : -1;
				at = Math.max(0, Math.min(options.length - 1, active + by));
			}
		} else if (event.key === 'Enter') {
			// The box can stand in a form, which must not be sent.
			event.preventDefault();
			if (open && ready) pick(options[active]);
			else wanted = open && text.trim() !== '';
		} else if (event.key === 'Escape' && open) {
			event.stopPropagation();
			open = false;
		}
	}

	/** Tell the text a moment after the last key. */
	function typed(): void {
		open = true;
		at = 0;
		clearTimeout(timer);
		timer = setTimeout(() => onType(text.trim()), PAUSE);
	}
</script>

<span class="combobox">
	<label for="{id}-box" class={{ 'sr-only': !visible }}>{label}</label>
	<input
		id="{id}-box"
		type="text"
		role="combobox"
		autocomplete="off"
		spellcheck="false"
		maxlength="256"
		{placeholder}
		{disabled}
		aria-expanded={open}
		aria-controls="{id}-list"
		aria-autocomplete="list"
		aria-activedescendant={open && options.length > 0 ? `${id}-${active}` : undefined}
		bind:this={input}
		bind:value={text}
		oninput={typed}
		onkeydown={key}
		onfocus={() => (open = true)}
		onblur={() => {
			open = false;
			wanted = false;
		}}
	/>
	<ul id="{id}-list" class="t-popup" role="listbox" aria-label={label} hidden={!open}>
		{#each options as o, i (o.key)}
			<!-- The box keeps the focus and has the keys; a pointer picks before the box is left. -->
			<li
				id="{id}-{i}"
				role="option"
				aria-selected={i === active}
				onpointerdown={(e) => {
					e.preventDefault();
					pick(o);
				}}
			>
				{o.label}
				{#if o.note}<span class="muted">{o.note}</span>{/if}
			</li>
		{:else}
			<li class="muted none" role="option" aria-selected="false" aria-disabled="true">
				{ready && text.trim() !== '' ? none : text.trim() === '' ? 'Type to find.' : 'Looking…'}
			</li>
		{/each}
	</ul>
</span>

<style>
	.combobox {
		position: relative;
		display: inline-flex;
		gap: 0.4rem;
		align-items: center;
		width: 22rem;
		max-width: 100%;
	}
	input {
		flex: 1;
		min-width: 0;
		padding: 0.2rem 0.5rem;
	}
	ul {
		position: absolute;
		top: calc(100% + 2px);
		right: 0;
		left: 0;
		z-index: 20;
		max-height: 17rem;
		margin: 0;
		padding: 0.25rem;
		overflow-y: auto;
		list-style: none;
		font-size: 0.9rem;
	}
	li {
		padding: 0.25rem 0.5rem;
		border-radius: 4px;
		cursor: pointer;
		overflow-wrap: anywhere;
	}
	li[aria-selected='true'] {
		background: var(--fill-selected);
	}
	.none {
		cursor: default;
	}
</style>
