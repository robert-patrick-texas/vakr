<!--
@component
The newest events and vakr's own health on the wall's overview (12.2 items 6 and 7, UI-013; Appendix
E.62 #26).

The events of every kind stand in one list, the newest first. A kind that vakr cannot produce now is
named, so that a quiet list is not taken for a quiet night. The health of each part stands under them
whatever the room.

Example: `<WallEvents feeds={o.events} health={o.health} {zone} />`
-->
<script lang="ts">
	import type { EventFeed, HealthView } from '#lib/api/types.ts';
	import { shortInstant } from '#lib/format/time.ts';
	import WallBlock from './WallBlock.svelte';

	interface Props {
		feeds: EventFeed[];
		health: HealthView;
		zone: string;
	}

	const { feeds, health, zone }: Props = $props();
	const events = $derived(
		feeds.flatMap((f) => f.rows).sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
	);
	const total = $derived(feeds.reduce((n, f) => n + f.total, 0));
	const missing = $derived(feeds.filter((f) => !f.available).length);
	const parts = $derived([
		{ name: 'Inventory', ok: health.metadata.value === 'ok', text: health.metadata.text },
		{ name: 'Telemetry', ok: health.telemetry.value === 'ok', text: health.telemetry.text },
		...health.collectors.map((c) => ({
			name: c.position,
			ok: c.state.value === 'healthy',
			text: `${c.state.text}, spool ${c.spool.text}`
		})),
		...(health.replication
			? [{ name: 'Replication', ok: !health.replication.stale, text: health.replication.text }]
			: [])
	]);
</script>

{#snippet foot()}
	<p class="health">
		{#each parts as part (part.name)}
			<span title={part.text}>
				<b class={part.ok ? 'good' : 'bad'} aria-hidden="true">{part.ok ? '✔' : '▲'}</b>
				{part.name}{#if !part.ok}: {part.text}{:else}<span class="sr-only">
						{`: ${part.text}`}
					</span>{/if}
			</span>
		{/each}
	</p>
{/snippet}

<WallBlock title="Recent events" more={total - events.length} {foot}>
	{#if events.length === 0}<p>None.</p>{/if}
	{#if missing > 0}<p class="muted">{missing} kinds of event are not available.</p>{/if}
	{#each events as e, i (i)}
		<p class="event" data-fit>
			<span class="muted">{shortInstant(e.at, zone)}</span>
			{e.subject}: {e.text}
		</p>
	{/each}
</WallBlock>

<style>
	p {
		margin: 0;
	}
	.event {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.health {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.8em;
		padding-top: 0.2em;
		border-top: 1px solid var(--border);
		font-size: 0.9em;
	}
	.good {
		color: var(--ink-good);
	}
	.bad {
		color: var(--ink-attention);
	}
</style>
