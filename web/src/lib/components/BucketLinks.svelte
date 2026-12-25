<!--
@component
How many devices need attention, are active, or are offline, each with a link to that list (12.2 item 1,
UI-008; Appendix E.62 #7).

Without `links` the counts are plain text: a section of a custom page counts some devices alone, and the list
would have others (E.63 #1).

Example: `<BucketLinks devices={overview.devices} />`
-->
<script lang="ts">
	import { devicesHref } from '#lib/links.ts';
	import type { OverviewAnswer } from '#lib/query/reads.ts';
	import Link from './Link.svelte';

	interface Props {
		devices: Pick<OverviewAnswer['devices'], 'counts' | 'total' | 'truncated'>;
		links?: boolean;
	}

	const { devices: d, links = true }: Props = $props();
	const BUCKETS = [
		['attention', 'Attention'],
		['active', 'Active'],
		['offline', 'Offline/Retired']
	] as const;
</script>

<p class="buckets" data-testid="buckets">
	{#each BUCKETS as [bucket, name] (bucket)}
		{#if links}
			<Link href={devicesHref({ bucket: [bucket] })}>{name}: <b>{d.counts[bucket]}</b></Link>
		{:else}<span>{name}: <b>{d.counts[bucket]}</b></span>{/if}
	{/each}
	<span class="muted">of {d.total}{d.truncated ? ' (truncated)' : ''}</span>
</p>

<style>
	.buckets {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 0.9rem;
		margin: 0;
		font-size: 0.93rem;
	}
</style>
