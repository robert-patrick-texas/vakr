<!--
@component
The newest events and vakr's own health on the wall's overview (12.2 items 6 and 7, UI-013; Appendix
E.62 #26).

The events of every kind stand in one list, the newest first. A kind that vakr cannot produce now is
named, so that a quiet list is not taken for a quiet night. What happened stands before the name, because the
end of a line is what a narrow block cuts: "20:36 went down hou-dc1-core-sw-01". The port and the reason go
under it where they have no room beside it. The health of each part stands
under them whatever the room.

Example: `<WallEvents feeds={o.events} health={o.health} {zone} />`
-->
<script lang="ts">
	import type { EventFeed, HealthView } from '#lib/api/types.ts';
	import MiddleCut from '#lib/components/MiddleCut.svelte';
	import { eventParts } from '#lib/format/events.ts';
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
		{const parts = $derived(eventParts(e))}
		<p class="event" data-fit title="{e.subject}: {e.text}">
			<span class="part">
				<span class="muted">{shortInstant(e.at, zone)}</span>
				<b class={{ bad: e.change === 'down', good: e.change === 'up' }}>{parts.what}</b>
				{#if parts.device}<MiddleCut text={parts.device} />{/if}
			</span>
			{#if parts.port || parts.why}
				<span class="part">
					{#if parts.port}<span>{parts.port}</span>{/if}
					{#if parts.why}<span class="why">{parts.why}</span>{/if}
				</span>
			{/if}
		</p>
	{/each}
</WallBlock>

<style>
	p {
		margin: 0;
	}
	/* Two parts, side by side or one under the other: what happened where, and then the port and the reason. */
	.event,
	.part {
		display: flex;
		gap: 0 0.4em;
		min-width: 0;
		white-space: nowrap;
	}
	.event {
		flex-wrap: wrap;
	}
	.part {
		max-width: 100%;
	}
	.part > :global(*) {
		flex: none;
	}
	.part > b {
		font-weight: 600;
	}
	.part > :global(.cut) {
		flex: 0 1 auto;
	}
	.part > .why {
		flex: 0 1 auto;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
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
