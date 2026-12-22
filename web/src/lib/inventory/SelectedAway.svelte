<!--
@component
Names the selected rows that the list on the page does not show (E.55 #16).

A selection lasts across pages and filters, so a change can reach a row that is out of
sight. The panel of the list says which ones. Up to `IN_FULL` names show at once. A longer
list folds, so that it does not push the page down: its count shows, and one press opens it.

Example: `<SelectedAway {selected} {labels} shown={rows.map((r) => r.device_id)} />`
-->
<script lang="ts">
	/** Names that show without a press (E.55 #16). */
	const IN_FULL = 10;

	interface Props {
		/** Selected UUIDs, from any page. */
		selected: string[];
		/** UUID to name, for the rows seen so far. */
		labels: Record<string, string>;
		/** The UUIDs of the rows that the list shows. */
		shown: string[];
	}

	const { selected, labels, shown }: Props = $props();
	const here = $derived(new Set(shown));
	const away = $derived(selected.filter((id) => !here.has(id)));
	const names = $derived(away.map((id) => labels[id] ?? id).join(', '));
</script>

{#if away.length > IN_FULL}
	<details class="away" data-testid="selected-away">
		<summary>Selected, not in this list: {away.length}</summary>
		<p>{names}</p>
	</details>
{:else if away.length > 0}
	<p class="away" data-testid="selected-away">Selected, not in this list: {names}.</p>
{/if}

<style>
	.away {
		margin: 0.2rem 0;
	}
</style>
