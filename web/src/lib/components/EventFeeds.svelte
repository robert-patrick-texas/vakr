<!--
@component
The recent events of the overview, each kind with its count (12.2 item 7, UI-008; E.56 #8, #10).

A feed that vakr cannot produce says so instead of looking empty. On a kiosk display the links are plain
text (UI-013).

Example: `<EventFeeds feeds={overview.events} {zone} />`
-->
<script lang="ts">
	import type { EventFeed } from '#lib/api/types.ts';
	import { formatZoned } from '#lib/format/time.ts';
	import { deviceHref } from '#lib/links.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import Link from './Link.svelte';

	interface Props {
		feeds: EventFeed[];
		zone: string;
		/** The feeds alone, for a section that has a frame and a title of its own (E.63 #1). */
		bare?: boolean;
	}

	const { feeds, zone, bare = false }: Props = $props();
	const kiosk = inKiosk();
	const FEEDS: Record<string, string> = {
		device_state: 'Devices down and back',
		link_state: 'Watched ports down and back',
		restart: 'Recent restarts',
		rediscovery: 'Rediscovery',
		identity_review: 'Identity reviews',
		telemetry_loss: 'Telemetry loss'
	};
</script>

{#snippet lists()}
	{#each feeds as feed (feed.kind)}
		<h3>{FEEDS[feed.kind] ?? feed.kind} ({feed.total})</h3>
		{#if !feed.available}
			<p class="muted">Not available: {feed.reason}</p>
		{:else if feed.rows.length === 0}
			<p class="muted">None{feed.reason ? `: ${feed.reason}` : ''}.</p>
		{:else}
			<ul>
				{#each feed.rows as e, i (i)}
					<li>
						{formatZoned(e.at, zone)}
						{#if e.device_id}<Link href={deviceHref(e.device_id)}>
								{e.subject}
							</Link>{:else}{e.subject}{/if}:
						{e.text}
						{#if feed.kind === 'identity_review' && !kiosk}<a href="/identity-reviews">
								review
							</a>{/if}
					</li>
				{/each}
			</ul>
		{/if}
	{/each}
{/snippet}

{#if bare}{@render lists()}{:else}
	<section class="card t-panel" aria-labelledby="events-h">
		<h2 id="events-h">Recent events</h2>
		{@render lists()}
	</section>
{/if}

<style>
	h2 {
		margin-top: 0;
	}
	h3 {
		margin: 0.5rem 0 0.1rem;
	}
	p {
		margin: 0.1rem 0;
	}
	ul {
		display: grid;
		gap: 0.25rem;
		margin: 0.2rem 0;
		padding: 0;
		list-style: none;
		font-size: 0.87rem;
	}
</style>
