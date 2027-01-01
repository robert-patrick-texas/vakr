<!--
@component
The controls of one section in the page editor: its place, its title, how it is drawn, and what it
covers (UI-004, UI-011; Appendix E.61 #4, E.63 #9, #11).

The table of kinds says which choices a kind has. The handle moves the section with a pointer or
with the arrow keys, and two buttons do the same.

Example: `<SectionControls bind:widget={entry.widget} place={0} count={3} … />`
-->
<script lang="ts">
	import type { DelayCollector, WidgetIn } from '#lib/api/types.ts';
	import { collectorName } from '#lib/format/collector-name.ts';
	import { LIMITS } from './editor.ts';
	import { KINDS, PER_SITE, WHICH } from './kinds.ts';
	import { lookChange, showsStates, withWhich } from './sections.ts';
	import SectionChoices from './SectionChoices.svelte';

	interface Props {
		widget: WidgetIn;
		/** Its place on the page, from 0, and how many there are. */
		place: number;
		count: number;
		/** Every collector; one alone leaves no choice (E.61 #12). */
		collectors: DelayCollector[];
		/** Devices that it covers, from the preview. */
		total: number | null;
		/** The words of its device terms, and the names of its interfaces, from the preview. */
		terms: Record<string, string>;
		names: Record<string, string>;
		/** The page is for any device, whose interfaces the sections take. */
		anyDevice: boolean;
		onMove: (to: number) => void;
		onGrab: (event: PointerEvent & { currentTarget: HTMLElement }) => void;
		onCopy: () => void;
		onRemove: () => void;
	}

	let { widget = $bindable(), place, count, collectors, total, terms, names, anyDevice, onMove, onGrab, onCopy, onRemove }: Props = $props(); // prettier-ignore
	const WIDTHS = [['full', 'Full'], ['half', 'Half']] as const; // prettier-ignore
	const HEIGHTS = [['low', 'Low'], ['middle', 'Middle'], ['high', 'High']] as const; // prettier-ignore
	const spec = $derived(KINDS[widget.kind]);
	const title = $derived(widget.title.trim() || spec.name);
	// The selects offer only the words of the API that the kind takes.
	const set = (change: object) => (widget = { ...widget, ...change } as WidgetIn);
	const read = (key: string): string =>
		String((widget as unknown as Record<string, unknown>)[key] ?? '');
	const sources = $derived([
		['both', collectors.length > 2 ? 'All' : 'Both'],
		...collectors.map((c) => [c.position, collectorName(c)])
	] as [string, string][]);
	const rules = $derived(
		widget.kind === 'interface_table' ? [...WHICH, ['ignored', 'Ignored, by name'] as const] : WHICH
	);

	/** What the other rule had chosen: a way back finds it again. */
	let aside: ReturnType<typeof withWhich>['aside'] = {};

	/**
	 * Change the rule for the interfaces: those chosen one by one take no selection of devices.
	 *
	 * @param which - The rule.
	 */
	function setWhich(which: string): void {
		const next = withWhich($state.snapshot(widget) as WidgetIn, which, aside);
		aside = next.aside;
		widget = next.widget;
	}

	/**
	 * Move the section with the arrow keys.
	 *
	 * @param event - The key, on the handle.
	 */
	function key(event: KeyboardEvent): void {
		const by = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }[event.key];
		if (!by) return;
		event.preventDefault();
		onMove(place + by);
	}
</script>

{#snippet pick(
	label: string,
	name: string,
	list: readonly (readonly [string, string])[],
	change?: (v: string) => void
)}
	<label>
		{label}
		<select
			value={read(name)}
			onchange={(e) => (change ?? ((v: string) => set({ [name]: v })))(e.currentTarget.value)}
		>
			{#each list as [value, words] (value)}<option {value}>{words}</option>{/each}
		</select>
	</label>
{/snippet}

<div class="controls" role="group" aria-label="Section {place + 1}: {title}">
	<div class="line">
		<button
			type="button"
			class="handle"
			aria-label="Move {title}, place {place + 1} of {count}. The arrow keys move it."
			onpointerdown={onGrab}
			onkeydown={key}
		>
			⠿
		</button>
		<button
			type="button"
			aria-label="Move {title} up"
			disabled={place === 0}
			onclick={() => onMove(place - 1)}
		>
			↑
		</button>
		<button
			type="button"
			aria-label="Move {title} down"
			disabled={place === count - 1}
			onclick={() => onMove(place + 1)}
		>
			↓
		</button>
		<label>
			Title <input maxlength={LIMITS.title} required bind:value={widget.title} data-title />
		</label>
		{#if spec.looks}
			{@render pick('Show as', 'look', spec.looks, (look) => set(lookChange(widget.kind, look)))}
		{/if}
		{@render pick('Width', 'width', WIDTHS)}
		{#if spec.height}{@render pick('Height', 'height', HEIGHTS)}{/if}
		{#if spec.collector && collectors.length > 1}
			{@render pick('Collector', 'collector', sources)}
		{/if}
		{#if widget.kind === 'devices' && !showsStates(read('look'))}
			{@render pick('Of each site', 'per_site', PER_SITE)}
		{/if}
		{#if spec.which}{@render pick('Interfaces', 'which', rules, setWhich)}{/if}
		{#if spec.limit && widget.kind !== 'ranking'}
			<label>
				{spec.limit.noun}
				<input
					type="number"
					min="1"
					max={spec.limit.most}
					value={read('limit')}
					onchange={(e) => {
						const most = spec.limit?.most ?? 1;
						const n = Math.round(Number(e.currentTarget.value)) || 1;
						set({ limit: Math.min(most, Math.max(1, n)) });
						e.currentTarget.value = read('limit');
					}}
				/>
			</label>
		{/if}
		<span class="end">
			<button type="button" onclick={onCopy} disabled={count >= LIMITS.widgets}>Copy</button>
			<button type="button" class="t-danger" onclick={onRemove}>Remove</button>
		</span>
	</div>
	<SectionChoices bind:widget {total} {terms} {names} {anyDevice} />
</div>

<style>
	.controls {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 0.35rem;
		margin-bottom: 0.4rem;
		padding-bottom: 0.4rem;
		border-bottom: 1px dashed var(--border);
	}
	.line {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.5rem;
		align-items: center;
		font-size: 0.87rem;
	}
	.line :is(button, select, input) {
		padding: 0.12rem 0.45rem;
	}
	.line input {
		width: 13rem;
	}
	.line input[type='number'] {
		width: 4rem;
	}
	.handle {
		cursor: grab;
		touch-action: none;
	}
	.end {
		display: inline-flex;
		gap: 0.3rem;
		margin-left: auto;
	}
</style>
