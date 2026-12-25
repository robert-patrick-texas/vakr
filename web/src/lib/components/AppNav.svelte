<!--
@component
Global navigation, global search, the signed-in user (12.1), and the theme menu (UI-018).

The items are those of 12.1: Overview, Devices, Interfaces, WAN, Sites,
Dashboards, Health, Search, and Admin for admins only (the API
still checks every admin request; hiding the link is not the control). The
current page is marked with `aria-current="page"`. The search box submits
to the search page; any interface's full history is two interactions away
(search, then the hit), UI-017. `<theme-menu>` is the shared element of
`static/themes/theme.js`, which the page's head loads (E.53).

Example: `<AppNav current="/devices" />`
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { session, isAdmin, signOut } from '#lib/api/session.svelte.ts';
	import { leaveAll } from '#lib/state/leaving.svelte.ts';

	interface Props {
		/** The current path, for `aria-current`. */
		current: string;
		/** The release, from `GET /api/v1/version`, or null until known. */
		version: string | null;
		/** This node's position and role, such as `west (peer)`, or null for a single node. */
		node?: string | null;
	}

	const { current, version, node = null }: Props = $props();
	let text = $state('');
	let signingOut = $state(false);

	const items = $derived([
		{ href: '/', label: 'Overview' },
		{ href: '/devices', label: 'Devices' },
		{ href: '/interfaces', label: 'Interfaces' },
		{ href: '/wan', label: 'WAN' },
		{ href: '/sites', label: 'Sites' },
		{ href: '/dashboards', label: 'Dashboards' },
		{ href: '/health', label: 'Health' },
		{ href: '/search', label: 'Search' },
		...(isAdmin() ? [{ href: '/admin', label: 'Admin' }] : [])
	]);

	/**
	 * Tell whether a nav item is the current section.
	 *
	 * @param href - The item's path.
	 * @returns True for the current page or one below it.
	 */
	function isCurrent(href: string): boolean {
		return href === '/' ? current === '/' : current === href || current.startsWith(`${href}/`);
	}

	/**
	 * Go to the search page with the box's text.
	 *
	 * @param event - The form submission.
	 */
	function search(event: SubmitEvent): void {
		event.preventDefault();
		const q = text.trim();
		if (q) void goto(`/search?q=${encodeURIComponent(q)}`);
	}

	/**
	 * Sign out, once nothing that was typed is lost; the layout returns to the sign-in page.
	 */
	async function leave(): Promise<void> {
		signingOut = true;
		try {
			await signOut();
		} finally {
			signingOut = false;
		}
	}
</script>

<header class="bar t-header">
	<a class="brand t-heading" href="/">vakr</a>
	<nav aria-label="Main">
		<ul>
			{#each items as item (item.href)}
				<li>
					<a
						class="t-tab"
						href={item.href}
						aria-current={isCurrent(item.href) ? 'page' : undefined}
					>
						{item.label}
					</a>
				</li>
			{/each}
		</ul>
	</nav>
	<form role="search" class="search" onsubmit={search}>
		<label for="global-search" class="sr-only">Search devices, interfaces, sites, circuits</label>
		<input
			id="global-search"
			type="search"
			maxlength="256"
			placeholder="Search name, address, circuit…"
			bind:value={text}
		/>
		<button type="submit">Search</button>
	</form>
	<div class="who">
		{#if session.info}
			<span>{session.info.name} <span class="muted">({session.info.role})</span></span>
			{#if session.info.kind === 'user'}
				<button type="button" onclick={() => leaveAll(leave)} disabled={signingOut}>
					Sign out
				</button>
			{/if}
		{/if}
		{#if node}<span class="muted version">{node}</span>{/if}
		{#if version}<span class="muted version">vakr {version}</span>{/if}
		<theme-menu></theme-menu>
	</div>
</header>

<style>
	.bar {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.5rem 1rem;
		padding: 0.5rem 1rem;
	}
	.brand {
		font-weight: 700;
		font-size: 1.15rem;
		text-decoration: none;
	}
	nav ul {
		display: flex;
		flex-wrap: wrap;
		gap: 0.25rem 0;
		list-style: none;
		margin: 0 -0.45rem;
		padding: 0;
	}
	/* At least 24 px high, so a link in a second row is a target of its own (WCAG 2.5.8). */
	nav a {
		display: inline-block;
		min-height: 24px;
		padding: 0.15rem 0.55rem;
	}
	/* The box gives up some of its width before the bar breaks into two rows, as it would with
	   the wide capitals of the Military tabs. */
	.search {
		display: flex;
		flex: 1 1 9rem;
		min-width: 0;
		max-width: max-content;
		gap: 0.3rem;
		margin-left: auto;
	}
	.search input {
		flex: 1;
	}
	.who {
		display: flex;
		gap: 0.6rem;
		align-items: center;
	}
	.who button {
		white-space: nowrap;
	}
	.version {
		font-size: 0.85em;
	}
</style>
