<!--
@component
What tells one interface from another, and what a person can do with it: the first lines of its
page (12.5, UI-002, E.56; Appendix E.58 #10, #16, #17).

The place stands above it all: region, site, device, interface (E.62 #19). The first line has the device and
the name, the port's state, its tiers, its alias, and the actions. The second starts with since when a port
is down and its last traffic, then the carrier, the circuit IDs, the tags and the comment. An operator
changes the last two where they stand (E.62 #23). **Edit** and **Pin** open their boxes here. A closed box keeps
what was typed in it, and the page asks before it is left with unsaved text (E.58 #18). An operator's
**Edit** has the comment and the tags alone.

Example: `<InterfaceHead detail={d} interfaceId={id} {zone}>…</InterfaceHead>`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { Snippet } from 'svelte';
	import { canAnnotate, canEditPages } from '#lib/api/session.svelte.ts';
	import type { InterfaceDetail, InterfaceRow } from '#lib/api/types.ts';
	import PinToDashboard from '#lib/dashboards/PinToDashboard.svelte';
	import { lossesText, portTimes, portWords } from '#lib/format/ports.ts';
	import { TIERS, markerWord } from '#lib/format/tiers.ts';
	import AnnotationPanel from '#lib/inventory/AnnotationPanel.svelte';
	import NoteInPlace from '#lib/inventory/NoteInPlace.svelte';
	import SourceLink from '#lib/inventory/SourceLink.svelte';
	import { interfacesHref } from '#lib/links.ts';
	import { annotationQuery } from '#lib/query/reads-inventory.ts';
	import { noteOf, pageState } from '#lib/state/page-state.ts';
	import Places from './Places.svelte';
	import PortCell from './PortCell.svelte';

	interface Props {
		detail: InterfaceDetail;
		interfaceId: string;
		zone: string;
		/** The list that the person came from, with its filters. */
		back?: string | null;
		/** Stands at the end of the actions. */
		children?: Snippet;
	}

	const { detail, interfaceId, zone, back = null, children }: Props = $props();
	const i = $derived(detail.interface);
	/** With no current values the state is not known, and the API says why. */
	const unread = $derived<Pick<InterfaceRow, 'link' | 'state'>>({
		link: {
			word: 'Unknown',
			level: 'neutral',
			since: null,
			last_traffic_at: null,
			reason: detail.telemetry.reason ?? 'no current values'
		},
		state: detail.telemetry
	});
	const current = $derived(
		detail.current?.current ?? { ...unread, state: { ...unread.state, value: null } }
	);
	const marks = $derived(
		detail.current?.ref.markers.map(markerWord) ?? [
			TIERS[i.interest],
			...(i.sticky ? ['Sticky'] : [])
		]
	);
	const annotation = createQuery(() => annotationQuery(interfaceId));
	const title = $derived(`${detail.current?.ref.device ?? ''} ${i.if_name || i.if_descr}`.trim());
	const tags = $derived(noteOf(pageState(annotation), (a) => a.tags.join(', ') || '—'));
	const times = $derived(portTimes(current.link, zone, new Date(detail.generated_at)));
	const whole = $derived(portWords(current.link, zone).title);
	const losses = $derived(lossesText(detail.links_lost));
	let open = $state<'edit' | 'pin' | null>(null);
	/** Once opened, a box stays on the page, and closing only hides it. */
	const seen = $state({ edit: false, pin: false });

	/**
	 * Open a box, or close it.
	 *
	 * @param box - The box.
	 */
	function toggle(box: 'edit' | 'pin'): void {
		open = open === box ? null : box;
		seen[box] = true;
	}
</script>

<Places
	site={detail.current?.ref.site ?? null}
	region={detail.current?.ref.region ?? null}
	device={{ id: i.device_id, name: detail.current?.ref.device ?? 'Device' }}
	name={i.if_name || i.if_descr}
	kind="interface"
	id={interfaceId}
/>
<header>
	<div class="first">
		<h1>
			<!-- The device is a link in the line above (E.62 #19). -->
			{detail.current?.ref.device ?? 'Device'} ›
			{i.if_name || i.if_descr}
		</h1>
		<PortCell {current} head />
		{#each marks as m (m)}<span class="mark t-badge">{m}</span>{/each}
		{#if i.if_alias}<span class="alias" title={i.if_alias}>{i.if_alias}</span>{/if}
		<div class="actions">
			{#if canEditPages()}
				<button
					type="button"
					aria-label="Pin to a dashboard"
					aria-expanded={open === 'pin'}
					aria-controls="interface-box"
					onclick={() => toggle('pin')}
				>
					Pin
				</button>
			{/if}
			{#if canAnnotate()}
				<button
					type="button"
					aria-expanded={open === 'edit'}
					aria-controls="interface-box"
					onclick={() => toggle('edit')}
				>
					Edit
				</button>
			{/if}
			{#if i.circuit_hid}
				<SourceLink kind="circuit" hid={i.circuit_hid}>Open in hirdir</SourceLink>
			{/if}
			{@render children?.()}
		</div>
	</div>
	<p class="second" data-testid="interface-line">
		{#if back}<a href={back}>← Back to the list</a>{/if}
		{#if times}<b class="times" data-testid="port-times" title={whole}>{times}</b>{/if}
		{#if losses}<b class="times losses" data-testid="port-losses">{losses}</b>{/if}
		{#if i.carrier || i.carrier_circuit_id}
			<span>
				{#if i.carrier}<a href={interfacesHref({ carrier: i.carrier })}>{i.carrier}</a>{/if}
				{#if i.carrier_circuit_id}circuit <b>{i.carrier_circuit_id}</b>{/if}
			</span>
		{/if}
		{#if i.enterprise_circuit_id}<span>enterprise ID <b>{i.enterprise_circuit_id}</b></span>{/if}
		<span class="tags" title={tags}>
			tags
			{#if annotation.data}
				<NoteInPlace kind="interface" note="tags" of={title} record={annotation.data} />
			{:else}{tags}{/if}
		</span>
		<span class="comment" title={i.comment || null}>
			comment:
			{#if annotation.data}
				<NoteInPlace kind="interface" note="comment" of={title} record={annotation.data} />
			{:else}{i.comment || '—'}{/if}
		</span>
	</p>
</header>
<div id="interface-box">
	<div hidden={open !== 'edit'}>
		{#if seen.edit}<AnnotationPanel {interfaceId} />{/if}
	</div>
	<div hidden={open !== 'pin'}>
		{#if seen.pin}<PinToDashboard {interfaceId} />{/if}
	</div>
</div>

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
	.mark {
		padding: 0 0.4rem;
		font-size: 0.8rem;
	}
	.alias {
		min-width: 0;
		color: var(--ink-secondary);
	}
	.actions {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.5rem;
		align-items: center;
		margin-left: auto;
		font-size: 0.93rem;
	}
	.actions > button {
		padding: 0.2rem 0.6rem;
	}
	.second {
		margin: 0.2rem 0 0;
		font-size: 0.93rem;
	}
	.comment {
		flex-grow: 1;
	}
	/* One line where the screen has the room, or a long alias would push the graphs down. The alias
	   and the comment give way first. What does not fit ends in "…", and Identity and circuit has
	   the whole. */
	@media (min-width: 60rem) {
		.first,
		.second {
			flex-wrap: nowrap;
		}
		.first > * {
			flex: none;
		}
		.first > h1 {
			max-width: 50%;
		}
		.first > .actions {
			flex-wrap: nowrap;
		}
		.first > .alias {
			flex: 0 1 auto;
		}
		.second,
		.alias,
		.second > * {
			overflow: hidden;
			white-space: nowrap;
		}
		.alias,
		.second > * {
			text-overflow: ellipsis;
		}
		.second > * {
			flex: none;
			max-width: 25%;
		}
		.second > .times {
			max-width: 45%;
		}
		.second > .tags {
			flex: 0 10 auto;
			min-width: 4rem;
		}
		.second > .comment {
			flex: 1 1000 auto;
			min-width: 4rem;
			max-width: none;
		}
		/* A value that is being changed has the room that it needs. */
		.second:has(:global([data-open])),
		.second > :has(:global([data-open])) {
			flex-wrap: wrap;
			overflow: visible;
			max-width: none;
			white-space: normal;
		}
		/* Inside the line's edge, which would cut an outline around the link. */
		.second a:focus-visible {
			outline-offset: -2px;
		}
	}
</style>
