<!--
@component
A short way from one custom page to another (UI-004).

The list is read when it is opened. A page that this release cannot read is named with the reason,
and not linked.

Example: `<OtherPages current={d.dashboard_id} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { dashboardsQuery } from '#lib/query/reads-dashboards.ts';

	interface Props {
		/** The page that is open. */
		current: string;
	}

	const { current }: Props = $props();
	let open = $state(false);
	let box: HTMLDetailsElement;
	const pages = createQuery(() => ({ ...dashboardsQuery(), enabled: open }));
	const others = $derived((pages.data?.rows ?? []).filter((r) => r.id !== current && !r.problem));

	/**
	 * Close the list when the keyboard or a press goes elsewhere.
	 *
	 * @param event - The focus that leaves, or the press.
	 */
	function away(event: FocusEvent | PointerEvent): void {
		const to = event instanceof FocusEvent ? event.relatedTarget : event.target;
		if (open && to instanceof Node && !box.contains(to)) open = false;
	}
</script>

<svelte:window onpointerdown={away} />

<!-- The keys belong to the button and the links inside: Escape closes, and leaving closes. -->
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<details
	bind:this={box}
	bind:open
	onfocusout={away}
	onkeydown={(e) => {
		if (e.key !== 'Escape' || !open) return;
		open = false;
		box.querySelector('summary')?.focus();
	}}
>
	<summary class="t-button">Other pages</summary>
	<div class="t-popup list">
		{#if pages.isPending}
			<p class="muted">Loading…</p>
		{:else if others.length === 0}
			<p class="muted">There is no other page.</p>
		{:else}
			<ul>
				{#each others as p (p.id)}<li><a href="/dashboards/{p.id}">{p.name}</a></li>{/each}
			</ul>
		{/if}
		<p><a href="/dashboards">All pages</a></p>
	</div>
</details>

<style>
	details {
		position: relative;
	}
	summary {
		padding: 0.2rem 0.6rem;
		cursor: pointer;
		list-style: none;
	}
	.list {
		position: absolute;
		right: 0;
		z-index: 20;
		width: max-content;
		max-width: 22rem;
		max-height: 24rem;
		padding: 0.4rem 0.8rem;
		overflow-y: auto;
		font-size: 0.93rem;
	}
	ul {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	li {
		margin: 0.25rem 0;
	}
	p {
		margin: 0.3rem 0;
	}
</style>
