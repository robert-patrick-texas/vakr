<!--
@component
One device in a list of devices by name, as a row of the table: state, name, site, loss and delay from
each collector, since when, and the last 24 hours (UI-005, MPOS-008; Appendix E.62 #2, #3 and #14).

Example: `<DeviceLine id={r.device_id} name={r.name} status={r.status} since={null} {now} {patterns} />`
-->
<script lang="ts" module>
	/** What a read of pings came to. */
	export type Pinged = 'loading' | 'failed' | 'read';

	/**
	 * Tell what several reads of pings came to.
	 *
	 * @param reads - The reads of a list.
	 * @returns The worst of them, for the devices that no answer names.
	 */
	export function pingedOf(reads: readonly { data: unknown; isError: boolean }[]): Pinged {
		if (reads.some((r) => r.isError && r.data === undefined)) return 'failed';
		return reads.some((r) => r.data === undefined) ? 'loading' : 'read';
	}
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { DelayRow, LatencyView, SiteSummary, StatusView } from '#lib/api/types.ts';
	import DayStrip from '#lib/charts/DayStrip.svelte';
	import { delayWords } from '#lib/format/delays.ts';
	import { siteHref } from '#lib/links.ts';
	import DeviceName from './DeviceName.svelte';
	import Link from './Link.svelte';
	import SinceText from './SinceText.svelte';
	import StatusBadge from './StatusBadge.svelte';

	interface Props {
		id: string;
		name: string;
		status: StatusView;
		since: string | null;
		/** Under the name: its kind, or its address. */
		about: string;
		/** Adds the site's cell. */
		site?: SiteSummary;
		now: Date;
		delay: DelayRow | undefined;
		ping: LatencyView | undefined;
		/** What the read of the pings came to, for a device that has none. */
		pinged: Pinged;
		/** The ID of the list's `StatePatterns`. */
		patterns: string;
		/** Inside a line that opened. */
		inside?: boolean;
		/** The order is held, and the newest list has no such device. */
		gone?: boolean | undefined;
		/** Stands for the name, where a press on it does something else than open the page. */
		title?: Snippet;
	}

	const {
		id,
		name,
		status,
		since,
		about,
		site,
		now,
		delay,
		ping,
		pinged,
		patterns,
		inside = false,
		gone = false,
		title
	}: Props = $props();
	const words = $derived(delayWords(delay));
</script>

<tr data-device={name} class={{ inside, gone }}>
	<td><StatusBadge narrow color={status.color} icon={status.icon} label={status.label} /></td>
	<td>
		{#if title}{@render title()}{:else}<DeviceName {id} {name} />{/if}
		<div class="muted small">{gone ? 'not in the new list' : about}</div>
	</td>
	{#if site}
		<td>
			{#if site.site_id === null}{site.name}{:else}
				<Link href={siteHref(site.site_id)}>{site.name}</Link>
			{/if}
			{#if site.region}<div class="muted small">{site.region}</div>{/if}
		</td>
	{/if}
	<td class="num" title={words.from}>
		<span class="line">{words.loss}</span>
		<div class="small line">{words.delay}<span class="sr-only">{`, ${words.from}`}</span></div>
	</td>
	<td><SinceText at={since} down={status.color === 'red'} {now} /></td>
	<td>
		{#if ping}
			<DayStrip view={ping} {patterns} />
		{:else}
			<span class="muted small" data-state={pinged === 'failed' ? 'failed' : null}>
				{{ loading: 'loading', failed: 'could not be read', read: 'not measured' }[pinged]}
			</span>
		{/if}
	</td>
</tr>

<style>
	.small {
		font-size: 0.85em;
	}
	.line {
		white-space: nowrap;
	}
	.gone {
		opacity: 0.6;
	}
	.inside td:first-child {
		padding-left: 1.4rem;
	}
</style>
