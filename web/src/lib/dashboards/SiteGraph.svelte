<!--
@component
One site: the ping of the device that stands for it, and the use of its WAN circuits under it, on
one width and one time (Appendix E.61 #11, E.63 #22; ICMP-009, MPOS-008, UI-010).

The head says how many of the chosen devices of the site need attention and names the worst one, so
that a device that answers never hides one that is down.

Example: `<SiteGraph {site} who={['…']} pings={ids} circuits={groups} wan … />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { InterfaceListRow, SiteGraphView } from '#lib/api/types.ts';
	import { hasReading } from '#lib/charts/latency.ts';
	import PingGraph from '#lib/charts/PingGraph.svelte';
	import Link from '#lib/components/Link.svelte';
	import DeviceName from '#lib/components/DeviceName.svelte';
	import PortLabel from '#lib/components/PortLabel.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { interfaceHref, siteHref } from '#lib/links.ts';
	import { pingsQuery } from '#lib/query/reads-sections.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';
	import TrafficGraph from './TrafficGraph.svelte';
	import { inWindow } from './window.ts';

	interface Props {
		site: SiteGraphView;
		/** The collectors to draw, each in a graph of its own. */
		who: string[];
		/** The devices whose pings are read with this one. */
		pings: readonly string[];
		/** The groups in which the circuits of the section are read. */
		circuits: readonly (readonly string[])[];
		wan: boolean;
		points: number;
		height: number;
	}

	const { site, who, pings, circuits, wan, points, height }: Props = $props();
	const page = frameOf();
	const id = $derived(site.device.device_id);
	const query = createQuery(() => ({
		...pingsQuery(pings, page().window, points, id),
		select: (views) => views.find((v) => v.device_id === id) ?? null
	}));
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) => d === null || (d.available && !d.positions.some(hasReading)),
			partial: (d) => (d ? completenessNotes(d, 'graph') : [])
		})
	);
	/** Traffic is counted by each collector: the one that is drawn, or the page's own. */
	const counter = $derived(who.length === 1 ? (who[0] ?? null) : page().collector);
	/**
	 * Name a circuit by its carrier.
	 *
	 * @param r - Its row.
	 * @returns The carrier with its circuit ID; empty for a circuit that nobody named.
	 */
	const carried = (r: InterfaceListRow) =>
		[r.ref.carrier, r.ref.carrier_circuit_id].filter(Boolean).join(', ');
	const circuitName = (r: InterfaceListRow) => carried(r) || `${r.ref.device} ${r.ref.name}`;
	const groupOf = (one: string) => circuits.find((g) => g.includes(one)) ?? [one];
</script>

<article class="t-panel site" data-site={site.site}>
	<p class="head">
		{#if site.site_id}
			<b><Link href={siteHref(site.site_id)}>{site.site}</Link></b>
		{:else}<b>{site.site}</b>{/if}
		{#if site.trouble > 0}
			<StatusBadge
				small
				color={site.worst.status.color}
				icon={site.worst.status.icon}
				label={site.worst.status.label}
			/>
			<span>
				<DeviceName
					id={site.worst.device.device_id}
					name={site.worst.device.name}
				/>{`, ${site.trouble} of ${site.devices} need attention`}
			</span>
		{:else}
			<span class="muted">
				{site.devices}
				{site.devices === 1 ? 'device' : 'devices'}, no trouble
			</span>
		{/if}
		<span class="to">ping to <DeviceName {id} name={site.device.name} /></span>
	</p>
	<PageStatus state={shown} label="Ping" emptyText="Not measured in this window.">
		{#snippet children(answer)}
			{#if answer}
				{const view = $derived(inWindow(answer, page()))}
				{#each view.positions as p (p.collector_id)}
					{#if who.includes(p.collector_id)}
						<PingGraph
							position={p}
							rtt={view.rtt_unit}
							window={view.window}
							now={view.generated_at}
							name="Ping from {p.position}"
							subject={site.site}
							{height}
						/>
					{/if}
				{/each}
			{/if}
		{/snippet}
	</PageStatus>
	{#if wan}
		{#each site.circuits as r (r.ref.interface_id)}
			<p class="circuit">
				{#if carried(r)}
					<Link href={interfaceHref(r.ref.interface_id)}>{carried(r)}</Link>
					<span class="muted"><PortLabel device={r.ref.device} port={r.ref.name} /></span>
				{:else}
					<Link href={interfaceHref(r.ref.interface_id)}>
						<PortLabel device={r.ref.device} port={r.ref.name} />
					</Link>
				{/if}
			</p>
			<TrafficGraph
				id={r.ref.interface_id}
				group={groupOf(r.ref.interface_id)}
				name="Use"
				subject={circuitName(r)}
				use
				collector={counter}
				{points}
				{height}
			/>
		{:else}
			<p class="muted">No WAN circuit at this site.</p>
		{/each}
		{#if site.circuits_total > site.circuits.length}
			<p class="muted">
				{site.circuits.length} of {site.circuits_total} WAN circuits of this site.
			</p>
		{/if}
	{/if}
</article>

<style>
	.site {
		min-width: 0;
		padding: 0.4rem 0.7rem 0.5rem;
	}
	.head,
	.circuit {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.7rem;
		align-items: baseline;
		margin: 0;
		font-size: 0.93rem;
	}
	.to {
		margin-left: auto;
	}
	.circuit {
		margin-top: 0.1rem;
	}
</style>
