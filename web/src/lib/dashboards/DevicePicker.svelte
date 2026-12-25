<!--
@component
Which devices a section covers: terms, each with or without, and a box that finds more (UI-004,
DASH-006; Appendix E.61 #7, #8, #20, E.63 #9).

A term is a device, a site, a region, an organization, a tag, a group, a kind, or a name pattern. The
number of devices stands beside them. No term means every device.

Example: `<DevicePicker bind:terms={w.devices} {words} total={12} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import type { DeviceChoice, SectionTerm } from '#lib/api/types.ts';
	import Combobox from '#lib/components/Combobox.svelte';
	import { choicesQuery } from '#lib/query/reads-page.ts';
	import { termKey } from './preview.svelte.ts';

	interface Props {
		terms: SectionTerm[];
		/** The words of each term, by `termKey`. */
		words: Record<string, string>;
		/** Devices that the terms cover; null while it is not known. */
		total: number | null;
	}

	let { terms = $bindable(), words, total }: Props = $props();
	/** Terms of one section, and name patterns among them (E.61). */
	const MOST = 40;
	const MOST_PATTERNS = 10;
	let q = $state('');
	/** The words of the terms that were chosen here, before the first preview names them. */
	const mine = $state<Record<string, string>>({});
	const found = createQuery(() => choicesQuery(q));
	const patterns = $derived(terms.filter((t) => t.by === 'pattern').length);
	const free = $derived(
		(found.data?.rows ?? []).filter(
			(c) =>
				!terms.some((t) => termKey(t) === termKey(c)) &&
				(c.by !== 'pattern' || patterns < MOST_PATTERNS)
		)
	);
	/**
	 * Tell whether a person typed the whole name: it comes before a pattern that starts so.
	 *
	 * @param c - The choice.
	 * @returns True for a device or a group of that name.
	 */
	const exact = (c: DeviceChoice) =>
		c.by !== 'pattern' && q !== '' && c.label.toLowerCase().endsWith(` ${q.toLowerCase()}`);
	const options = $derived(
		[...free.filter(exact), ...free.filter((c) => !exact(c))].map((c) => ({
			key: termKey(c),
			label: c.label,
			note: `${c.devices} ${c.devices === 1 ? 'device' : 'devices'}`
		}))
	);
	const nameOf = (t: SectionTerm) => words[termKey(t)] ?? mine[termKey(t)] ?? `${t.by} …`;

	/**
	 * The term of a choice.
	 *
	 * @param c - The choice.
	 * @returns The term, with its devices in.
	 */
	function termOf(c: DeviceChoice): SectionTerm {
		if (c.by === 'kind' || c.by === 'pattern')
			return { by: c.by, text: c.text ?? '', without: false };
		return { by: c.by, id: c.id ?? '', without: false };
	}

	/**
	 * Add a term.
	 *
	 * @param key - The choice.
	 */
	function add(key: string): void {
		const choice = free.find((c) => termKey(c) === key);
		if (!choice) return;
		mine[key] = choice.label;
		terms = [...terms, termOf(choice)];
		announce(`Added ${choice.label}`);
	}

	/**
	 * Turn a term between with and without.
	 *
	 * @param term - The term.
	 */
	function turn(term: SectionTerm): void {
		terms = terms.map((t) => (t === term ? { ...t, without: !t.without } : t));
		announce(`${term.without ? 'With' : 'Without'} ${nameOf(term)}`);
	}

	/**
	 * Take a term out.
	 *
	 * @param term - The term.
	 */
	function drop(term: SectionTerm): void {
		terms = terms.filter((t) => t !== term);
		announce(`Took out ${nameOf(term)}`);
	}
</script>

<div class="picker" role="group" aria-label="Devices">
	<b>Devices</b>
	{#each terms as t (termKey(t))}
		<span class="t-badge term">
			<button
				type="button"
				aria-pressed={t.without}
				aria-label="Without {nameOf(t)}"
				title="Change between with and without"
				onclick={() => turn(t)}
			>
				{t.without ? 'without' : 'with'}
			</button>
			{nameOf(t)}
			<button type="button" aria-label="Take out {nameOf(t)}" onclick={() => drop(t)}>×</button>
		</span>
	{:else}
		<span class="muted">every device</span>
	{/each}
	<Combobox
		label="Add devices"
		placeholder="Add a device, a group, or a pattern such as *-rtr-*"
		{options}
		answered={found.data ? q : null}
		none="No device, group or kind fits."
		disabled={terms.length >= MOST}
		onType={(text) => (q = text)}
		onPick={add}
	/>
	<span role="status" data-testid="device-count">
		{total === null ? '' : `${total} ${total === 1 ? 'device' : 'devices'}`}
	</span>
</div>

<style>
	.picker {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.5rem;
		align-items: center;
		font-size: 0.87rem;
	}
	.term {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
		max-width: 100%;
		padding: 0.05rem 0.2rem;
		overflow-wrap: anywhere;
	}
	.term button {
		min-width: 24px;
		min-height: 24px;
		padding: 0 0.4rem;
	}
</style>
