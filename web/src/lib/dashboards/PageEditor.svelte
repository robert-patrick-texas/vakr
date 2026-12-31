<!--
@component
The editor of a custom page, on the page itself (UI-004, SEC-006, DB-003, UI-011; ADR-041; Appendix
E.63 #9 to #13).

Each section has its controls above what it shows, and the drawing follows the typing. A section
moves with a pointer, with the arrow keys or with buttons. One that is taken off leaves an Undo in its place. The
bar at the foot saves. Saving creates the page (POST) or changes it based on the version the editor
opened (PATCH, DB-003): if someone else saved in between, nothing typed is lost, and the person can save it as a page of
its own or open the other version. Writes send the CSRF token and are never retried (ADR-035 #6).

Example: `<PageEditor initial={newDraft()} id={null} version={null} {range} … />`
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { tick } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { describeFailure } from '#lib/api/errors.ts';
	import type { DashboardView } from '#lib/api/types.ts';
	import { query as qs } from '#lib/links.ts';
	import type { GraphRange } from '#lib/state/range.ts';
	import { changed, guardUnsaved } from '#lib/state/unsaved.ts';
	import AddSection from './AddSection.svelte';
	import DeviceBar from './DeviceBar.svelte';
	import { SectionDrag } from './drag.svelte.ts';
	import type { Draft } from './editor.ts';
	import { LIMITS } from './editor.ts';
	import { kindName, type Kind } from './kinds.ts';
	import PageBody from './PageBody.svelte';
	import { PageDraft, type Entry } from './page-draft.svelte.ts';
	import { setPageMemory } from './page-memory.ts';
	import PageFields from './PageFields.svelte';
	import { Preview } from './preview.svelte.ts';
	import SaveBar from './SaveBar.svelte';
	import SectionControls from './SectionControls.svelte';
	import type { Placed } from './placed.ts';
	import SectionGrid from './SectionGrid.svelte';

	interface Props {
		initial: Draft;
		/** The page being changed, or null for a new one. */
		id: string | null;
		/** The version the editor opened (DB-003), or null for a new one. */
		version: number | null;
		/** The device that a page for any device is previewed for. */
		device: string | null;
		/** This address for another device. */
		to: (device: string) => string;
		range: GraphRange;
		/** Hears a new range, and whether it was picked on a graph (E.77). */
		onRange: (range: GraphRange, picked: boolean) => void;
		/** Opens the stored page after a conflict. */
		onReload?: () => void;
	}

	const { initial, id, version, device, to, range, onRange, onReload }: Props = $props();
	// svelte-ignore state_referenced_locally
	const page = new PageDraft(initial);
	const before = $state.snapshot(page.draft);
	const preview = new Preview(
		() => page,
		() => device
	);
	const drag = new SectionDrag();
	const STARTS = ['about', 'copy', 'site', 'from', 'with', 'id'];
	setPageMemory();
	let saved = false;
	guardUnsaved(
		() => !saved && changed($state.snapshot(page.draft), before),
		() => saved,
		// What a new page starts from is in the address: another start is another editor.
		(to, from) =>
			STARTS.every((s) => `${to.searchParams.getAll(s)}` === `${from.searchParams.getAll(s)}`)
	);
	const anyDevice = $derived(page.about === 'device');
	/** Before the first preview the sections still need a page around them. */
	const around = $derived(preview.view ?? empty());
	const sections = $derived(page.entries.map(place));

	/**
	 * A page's answer that holds nothing yet.
	 *
	 * @returns The answer.
	 */
	function empty(): DashboardView {
		const none = { text: 'ok', value: 'ok', reason: null, stale: false };
		return { dashboard_id: '', name: '', description: '', refresh_s: 60, version: 1, widgets: [],
			collector_id: null, position: '', telemetry: none, truncated: false, about: page.about,
			generated_at: new Date().toISOString(), collectors: [], device: null, previous: null, next: null }; // prettier-ignore
	}

	/**
	 * Place a section with what the preview has of it.
	 *
	 * @param entry - The section.
	 * @returns What the grid draws.
	 */
	function place(entry: Entry): Placed {
		const { key, widget, gone } = entry;
		const found = preview.of(key);
		// A preview of another kind of drawing is of before the last change: the section waits for its own.
		return {
			key,
			gone,
			number: found?.number ?? 0,
			title: widget.title.trim() || kindName(widget.kind),
			kind: widget.kind,
			half: widget.width === 'half',
			view: found?.view ?? null
		};
	}

	/**
	 * Move a section, say where it is now, and keep the keyboard on its handle.
	 *
	 * @param entry - The section.
	 * @param next - Its new place, from 0.
	 */
	async function move(entry: Entry, next: number): Promise<void> {
		const at = page.moveTo(entry.key, next);
		announce(`${kindName(entry.widget.kind)}, place ${at + 1} of ${page.shown.length}`);
		await tick();
		control(entry.key, '.handle')?.focus();
	}

	/**
	 * Find a control of a section.
	 *
	 * @param key - The section.
	 * @param selector - The control.
	 * @returns The element, once it is drawn.
	 */
	function control(key: string, selector: string): HTMLElement | null {
		const at = page.entries.findIndex((e) => e.key === key);
		return document.querySelector(`[data-section="${at}"] ${selector}`);
	}

	/**
	 * Go to a section that was just made.
	 *
	 * @param key - The section.
	 * @param words - What happened.
	 */
	async function show(key: string | null, words: string): Promise<void> {
		if (key === null) return;
		announce(words);
		await tick();
		const title = control(key, '[data-title]');
		title?.focus();
		title?.closest('section')?.scrollIntoView({ block: 'nearest' });
	}

	const add = (kind: Kind) => void show(page.add(kind), `Added ${kindName(kind)}`);

	/**
	 * Take a section off, with the keyboard on the Undo that is in its place.
	 *
	 * @param entry - The section.
	 */
	async function remove(entry: Entry): Promise<void> {
		page.setGone(entry.key, true);
		announce(`${entry.widget.title} is off the page. Undo is in its place.`);
		await tick();
		document.querySelector<HTMLElement>(`[data-undo="${entry.key}"]`)?.focus();
	}

	/**
	 * Leave the editor for the page after a save, or for the list after a deletion.
	 *
	 * @param one - The page; empty when it is gone.
	 */
	function leave(one: string): void {
		saved = true;
		void goto(one === '' ? '/dashboards' : `/dashboards/${one}${qs({ device })}`);
	}
</script>

<PageFields
	bind:name={page.name}
	bind:description={page.description}
	bind:refresh={page.refresh}
	about={page.about}
/>
{#if anyDevice && preview.last}
	<DeviceBar view={preview.last} instead={preview.view ? null : 'Loading the device…'} {to} />
{/if}
{#if preview.error}
	<p class="notice t-message t-attention" role="status" data-testid="preview-error">
		No preview of the newest change: {describeFailure(preview.error).detail}
	</p>
{/if}
<PageBody view={around} {range} {onRange}>
	<SectionGrid {sections} {drag}>
		{#snippet controls(n)}
			{const entry = $derived(page.entries[n])}
			{#if entry}
				{const shown = $derived(sections[n]?.view)}
				<SectionControls
					bind:widget={entry.widget}
					place={page.placeOf(entry.key)}
					count={page.shown.length}
					collectors={around.collectors}
					total={shown && 'selection' in shown ? (shown.selection?.total ?? null) : null}
					terms={preview.terms}
					names={preview.interfaces}
					{anyDevice}
					onMove={(next) => void move(entry, next)}
					onGrab={(e) =>
						drag.start(e, entry.key, n, (gap) => void move(entry, page.dropAt(entry.key, gap)))}
					onCopy={() => void show(page.copy(entry.key), `Copied ${entry.widget.title}`)}
					onRemove={() => void remove(entry)}
				/>
			{/if}
		{/snippet}
		{#snippet waiting(n)}
			{const entry = $derived(page.entries[n])}
			{#if entry}<p class="muted">{preview.waitWords(entry.widget)}</p>{/if}
		{/snippet}
		{#snippet left(n)}
			{const entry = $derived(page.entries[n])}
			{#if entry}
				<p class="notice t-message t-neutral" data-testid="removed">
					“{entry.widget.title || kindName(entry.widget.kind)}” is off this page.
					<button
						type="button"
						data-undo={entry.key}
						onclick={() => {
							page.setGone(entry.key, false);
							void show(entry.key, `${entry.widget.title} is back`);
						}}
					>
						Undo
					</button>
				</p>
			{/if}
		{/snippet}
	</SectionGrid>
</PageBody>
{#if page.shown.length === 0}
	<p class="muted">An empty page. Add its first section here.</p>
{/if}
<AddSection {anyDevice} full={page.shown.length >= LIMITS.widgets} onAdd={add} />
<SaveBar {page} {id} {version} {device} {onReload} onSaved={leave} />
