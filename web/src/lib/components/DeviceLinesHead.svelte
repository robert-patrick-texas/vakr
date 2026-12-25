<!--
@component
The head of a table of `DeviceLine` rows, with the key of its strips (UI-005, WEB-T09; Appendix E.62 #3,
E.63 #31).

Where there is little room the site and since when have no column: the site stands under the name, and the
list writes the key of the strips above the table.

Example: `<DeviceLinesHead {patterns} time="Last 24 h" />`
-->
<script lang="ts">
	import PingKey from '#lib/charts/PingKey.svelte';

	interface Props {
		/** The ID of the list's `StatePatterns`. */
		patterns: string;
		/** The time that the strips cover. */
		time: string;
		/** The rows have no cell for the site and none for since when. */
		brief?: boolean;
	}

	const { patterns, time, brief = false }: Props = $props();
</script>

<thead>
	<tr>
		<th scope="col">State</th>
		<th scope="col">Device</th>
		{#if !brief}<th scope="col">Site</th>{/if}
		<th scope="col" class="num">Loss / delay</th>
		{#if !brief}<th scope="col">Since</th>{/if}
		<th scope="col">
			{time}{#if !brief}<PingKey {patterns} />{/if}
		</th>
	</tr>
</thead>
