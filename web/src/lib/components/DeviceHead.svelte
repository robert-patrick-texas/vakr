<!--
@component
What tells one device from another, and what a person can do with it: the first lines of its page
(12.4, UI-003, META-020; Appendix E.58 #2, #7, #8).

The first line has the name, the state in words with since when, and the actions. The second has
the organization, the address, the site and the region as links, the tags and the comment, on one
line; **All facts** has the whole comment. **Set state** opens its box here. A viewer has the same box
as **State**, without the choice. A device that is down says when it last answered.

Example: `<DeviceHead detail={d} deviceId={id} {rediscovery} last={lastAnswer(view)} {zone} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { canAnnotate, canSetState } from '#lib/api/session.svelte.ts';
	import type { DeviceAnswer } from '#lib/api/types.ts';
	import { downWords, sinceWords, type LastAnswer } from '#lib/format/since.ts';
	import DeviceState from '#lib/inventory/DeviceState.svelte';
	import SourceLink from '#lib/inventory/SourceLink.svelte';
	import { devicesHref } from '#lib/links.ts';
	import type { Rediscovery } from '#lib/operations/rediscovery.svelte.ts';
	import { sitesQuery } from '#lib/query/reads-catalog.ts';
	import { deviceRecordQuery } from '#lib/query/reads-inventory.ts';
	import ReadingText from './ReadingText.svelte';
	import RediscoverPanel from './RediscoverPanel.svelte';
	import StatusBadge from './StatusBadge.svelte';

	interface Props {
		detail: DeviceAnswer;
		deviceId: string;
		rediscovery: Rediscovery;
		/** The last answer in the graph's window; left out where the window does not end now. */
		last: LastAnswer | null | undefined;
		zone: string;
	}

	const { detail, deviceId, rediscovery, last, zone }: Props = $props();
	const row = $derived(detail.row);
	const record = createQuery(() => deviceRecordQuery(deviceId));
	const sites = createQuery(() => sitesQuery());
	const siteId = $derived(record.data?.site_id ?? null);
	const regionId = $derived(sites.data?.items.find((s) => s.id === siteId)?.region?.id ?? null);
	const comment = $derived(record.data?.comment ?? '');
	let stateOpen = $state(false);
	const since = $derived.by(() => {
		const now = new Date(detail.generated_at);
		// Red is the one colour of a device that gives no answer (12.8).
		if (row.status.color === 'red') return downWords(row.status_since, last, zone, now);
		return sinceWords(row.status_since, zone, now);
	});
</script>

<header class="device-header">
	<div class="first">
		<h1>{row.name}</h1>
		<StatusBadge color={row.status.color} icon={row.status.icon} label={row.status.label} />
		{#if since}<span data-testid="status-since">{since}</span>{/if}
		<div class="actions">
			<button
				type="button"
				aria-expanded={stateOpen}
				aria-controls="state-box"
				onclick={() => (stateOpen = !stateOpen)}
			>
				{canSetState() ? 'Set state' : 'State'}
			</button>
			{#if canSetState()}
				<button type="button" disabled={rediscovery.busy} onclick={rediscovery.ask}>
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
	</div>
	<p class="second header-facts" data-testid="device-line">
		{#if row.operator}<b data-testid="organization">{row.operator}</b>{/if}
		<span class="mono">{row.address}</span>
		<span>
			{#if siteId}<a href={devicesHref({ site: siteId })}>{row.site.text}</a>{:else}<ReadingText
					reading={row.site}
				/>{/if}
			{#if row.region.value !== null}
				({#if regionId}<a href={devicesHref({ region: regionId })}>{row.region.text}</a>{:else}{row
						.region.text}{/if})
			{/if}
		</span>
		<span>
			tags
			{#each row.tags as t (t)}<a class="tag" href={devicesHref({ search: t })}>
					{t}
				</a>{:else}—{/each}
		</span>
		{#if comment}<span class="comment" title={comment}>comment: {comment}</span>{/if}
	</p>
</header>
<div id="state-box">
	{#if stateOpen}<DeviceState {deviceId} />{/if}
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
	h1 {
		margin: 0;
		overflow-wrap: anywhere;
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
	/* One line of it: a comment holds up to 4,096 characters, and All facts has the whole. */
	.comment {
		flex: 1 1 12rem;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
</style>
