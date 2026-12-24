<!--
@component
The button of a list's filters that opens the ones with no room in the row, and says how many of
those are in use (12.3, 12.5, E.59 #10).

Example: `<MoreFilters used={2} {open} onToggle={() => (open = !open)} />`
-->
<script lang="ts">
	interface Props {
		/** How many of the filters under it narrow the list, or change its values. */
		used: number;
		open: boolean;
		onToggle: () => void;
	}

	const { used, open, onToggle }: Props = $props();
</script>

<button type="button" aria-expanded={open} onclick={onToggle} data-testid="more-filters">
	More filters{used > 0 ? ` (${used})` : ''}
	<span aria-hidden="true">{open ? '▾' : '▸'}</span>
</button>
