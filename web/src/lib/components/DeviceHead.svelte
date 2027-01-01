<!--
@component
What tells one device from another, and what a person can do with it: the first lines of its page
(12.4, UI-003, META-020; Appendix E.58 #2, #7, #8).

The place stands above it all: region, site, device (E.62 #19). The first line has the name, the state and
the actions. The second starts with since when a device is down and when it last answered. Then come who
polls it, where a person set a collector to Off (E.86 #4), the organization, the address, the tags and the
comment, on one line whatever their length; **All facts** has the whole of each. An operator changes the tags and the comment where they stand (E.62 #23). **Set state** opens its box here, and what is in the box stays while it is closed. Where there is
no choice to make, for a viewer and for a retired device, the button reads **State**.

Example: `<DeviceHead detail={d} deviceId={id} {rediscovery} last={lastAnswer(view)} {zone} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { canAnnotate, canSetState } from '#lib/api/session.svelte.ts';
	import type { DeviceAnswer, Reading } from '#lib/api/types.ts';
	import { collectorName } from '#lib/format/collector-name.ts';
	import { positionWords } from '#lib/format/status.ts';
	import { downWords, sinceWords, type LastAnswer } from '#lib/format/since.ts';
	import DeviceState from '#lib/inventory/DeviceState.svelte';
	import NoteInPlace from '#lib/inventory/NoteInPlace.svelte';
	import SourceLink from '#lib/inventory/SourceLink.svelte';
	import { devicesHref } from '#lib/links.ts';
	import type { Rediscovery } from '#lib/operations/rediscovery.svelte.ts';
	import { deviceRecordQuery } from '#lib/query/reads-inventory.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import Places from './Places.svelte';
	import RediscoverPanel from './RediscoverPanel.svelte';
	import StatusBadge from './StatusBadge.svelte';

	interface Props {
		detail: DeviceAnswer;
		deviceId: string;
		rediscovery: Rediscovery;
		/** The last answer in the graph's window; left out where the window does not end now. */
		last: LastAnswer | null | undefined;
		zone: string;
		/** `h3` inside a section of a custom page, which has a heading of its own (E.63 #1). */
		heading?: 'h1' | 'h3';
	}

	const { detail, deviceId, rediscovery, last, zone, heading = 'h1' }: Props = $props();
	const own = $props.id();
	const box = $derived(heading === 'h1' ? 'state-box' : own);
	/** On a wall display nothing leads away, and nothing is changed (UI-013). */
	const kiosk = inKiosk();
	const to = (href: string) => (kiosk ? undefined : href);
	const row = $derived(detail.row);
	const record = createQuery(() => deviceRecordQuery(deviceId));
	// From the device's own answer: the record behind the change in place may fail to load (E.58 #3).
	const fact = (label: string) =>
		(detail.facts.find(([name]) => name === label)?.[1] as Reading | undefined)?.value ?? '';
	const comment = $derived(String(fact('Comment')));
	/** Only where a person set a collector to Off (E.86 #4). */
	const polledBy = $derived(
		fact('Polled by') &&
			row.positions
				.filter((p) => p.mode !== 'off')
				.map(collectorName)
				.join(' and ')
	);
	const said = (p: DeviceAnswer['row']['positions'][number]) =>
		`${p.position}: ${positionWords(p)}`;
	const settable = $derived(canSetState() && row.admin_state !== 'retired');
	let stateOpen = $state(false);
	let stateSeen = $state(false);
	const since = $derived.by(() => {
		const now = new Date(detail.generated_at);
		// Red is the one colour of a device that gives no answer (12.8).
		if (row.status.color === 'red') return downWords(row.status_since, last, zone, now);
		return sinceWords(row.status_since, zone, now);
	});
</script>

<Places
	site={row.site.value === null ? null : String(row.site.value)}
	region={row.region.value === null ? null : String(row.region.value)}
	name={row.name}
	kind="device"
	id={deviceId}
	inside={heading === 'h3'}
/>
<header class="device-header">
	<div class="first">
		<svelte:element this={heading} class="title">{row.name}</svelte:element>
		<StatusBadge color={row.status.color} icon={row.status.icon} label={row.status.label} />
		{#if !kiosk}
			<div class="actions">
				<button
					type="button"
					aria-expanded={stateOpen}
					aria-controls={box}
					onclick={() => {
						stateOpen = !stateOpen;
						stateSeen = true;
					}}
				>
					{settable ? 'Set state' : 'State'}
				</button>
				{#if canSetState()}
					<button type="button" aria-disabled={rediscovery.busy} onclick={rediscovery.ask}>
						Discover now
					</button>
				{/if}
				{#if canAnnotate()}
					<a class="t-button" href="/devices/{deviceId}/edit" aria-label="Edit device">Edit</a>
				{/if}
				{#if row.source}
					<SourceLink kind={row.form} hid={row.hid}>Open in {row.source}</SourceLink>
				{/if}
			</div>
		{/if}
	</div>
	<p class="second header-facts" data-testid="device-line">
		{#if since}<b class="whole" data-testid="status-since">{since}</b>{/if}
		{#if row.operator}
			<b data-testid="organization" title={row.operator}>{row.operator}</b>
		{/if}
		{#if polledBy}
			<span class="whole" data-testid="polled-by" title={row.positions.map(said).join(', ')}>
				Polled by {polledBy}
			</span>
		{/if}
		<span class="mono whole">{row.address}</span>
		<span class="tags" title={row.tags.join(', ') || null}>
			tags
			<NoteInPlace kind="device" note="tags" of={row.name} record={record.data}>
				{#each row.tags as t (t)}<a class="tag" href={to(devicesHref({ search: t }))}>
						{t}
					</a>{:else}—{/each}
			</NoteInPlace>
		</span>
		<span class="comment">
			comment:
			{#if record.data}
				<NoteInPlace kind="device" note="comment" of={row.name} record={record.data} />
			{:else}
				<span title={comment || null}>{comment || '—'}</span>
			{/if}
		</span>
	</p>
</header>
<div id={box} hidden={!stateOpen}>
	{#if stateSeen}<DeviceState {deviceId} />{/if}
</div>
{#if canSetState()}<RediscoverPanel {rediscovery} line />{/if}

<style>
	.first,
	.second {
		display: flex;
		flex-wrap: wrap;
		gap: 0.1rem 0.8rem;
		align-items: center;
	}
	.title {
		margin: 0;
		font-size: 1.45rem;
		overflow-wrap: anywhere;
	}
	/* A long state, such as "Unknown — no fresh observation", is wider than a phone (WCAG 1.4.10). */
	.first > :global(.status) {
		white-space: normal;
	}
	.actions {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.5rem;
		align-items: center;
		margin-left: auto;
		font-size: 0.93rem;
	}
	.actions :is(button, a) {
		padding: 0.2rem 0.6rem;
	}
	.second {
		margin: 0.2rem 0 0;
		font-size: 0.93rem;
	}
	.tag {
		margin-left: 0.3rem;
	}
	.comment {
		flex-grow: 1;
	}
	/* One line where the screen has the room, or a long name in it would push the graphs down.
	   The comment gives way first, then the organization and the tags. What does not fit ends in
	   "…", and All facts has the whole. */
	@media (min-width: 60rem) {
		.first,
		.second {
			flex-wrap: nowrap;
		}
		.first > :global(.status) {
			white-space: nowrap;
		}
		.actions {
			flex: none;
			flex-wrap: nowrap;
		}
		.second,
		.second > * {
			overflow: hidden;
			white-space: nowrap;
		}
		.second > * {
			flex-shrink: 10;
			min-width: 4rem;
			text-overflow: ellipsis;
		}
		.second > .whole {
			flex: none;
			min-width: 0;
			max-width: 45%;
		}
		.second > .comment {
			flex-shrink: 1000;
		}
		/* A value that is being changed has the room that it needs. */
		.second:has(:global([data-open])),
		.second > :has(:global([data-open])) {
			flex-wrap: wrap;
			overflow: visible;
			white-space: normal;
		}
		/* Inside the line's edge, which would cut an outline around the link. */
		.second a:focus-visible {
			outline-offset: -2px;
		}
	}
</style>
