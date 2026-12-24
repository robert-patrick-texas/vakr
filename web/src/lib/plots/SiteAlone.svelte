<!--
@component
Turns a latency map to one site alone, with every device of it (Appendix E.63 #15).

Example: `<SiteAlone devices={selection.devices} value="" onChoose={set} />`
-->
<script lang="ts">
	import type { DeviceRef } from '#lib/api/types.ts';

	interface Props {
		devices: DeviceRef[];
		/** The site's UUID, or empty for all sites. */
		value: string;
		onChoose: (site: string) => void;
	}

	const { devices, value, onChoose }: Props = $props();
	const id = $props.id();
	const words = new Intl.Collator('en', { numeric: true });
	const sites = $derived(
		[...Map.groupBy(devices, (d) => d.site_id ?? '')]
			.flatMap(([key, list]) => (key ? [{ key, name: list[0]?.site ?? key }] : []))
			.sort((a, b) => words.compare(a.name, b.name))
	);
</script>

{#if sites.length > 0}
	<label for={id}>
		Only the site
		<select {id} {value} onchange={(e) => onChoose(e.currentTarget.value)}>
			<option value="">All of them</option>
			{#each sites as s (s.key)}<option value={s.key}>{s.name}</option>{/each}
		</select>
	</label>
{/if}

<style>
	label {
		color: var(--ink-secondary);
		font-size: 0.87rem;
	}
	select {
		padding: 0.15rem 0.4rem;
	}
</style>
