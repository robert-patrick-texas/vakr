<!--
@component
The box in the head of a list's selection column: it ticks or clears every row on the page
(META-009, META-013, E.59 #11).

It is half ticked while only some of the rows are ticked.

Example: `<PickAll keys={ids} {selected} onChange={selectPage} />`
-->
<script lang="ts">
	interface Props {
		/** The keys of the rows on this page. */
		keys: string[];
		/** The keys that are ticked, from any page. */
		selected: string[];
		/** Called with the box itself, which the page keeps in its place. */
		onChange: (on: boolean, box: HTMLInputElement) => void;
	}

	const { keys, selected, onChange }: Props = $props();
	const ticked = $derived(keys.filter((k) => selected.includes(k)).length);
</script>

<input
	type="checkbox"
	aria-label="Select all {keys.length} on this page"
	checked={ticked > 0 && ticked === keys.length}
	indeterminate={ticked > 0 && ticked < keys.length}
	onchange={(e) => onChange(e.currentTarget.checked, e.currentTarget)}
/>
