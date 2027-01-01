<!--
@component
Admin tasks available in the web UI (12.1 "Admin", admin only).

The page links to the identity reviews and the keywords, lists the collectors, where one that is
gone for good is retired (E.89), and the newest
rediscoveries (asked for on a device's page, DISC-003), has the two settings of the
plots of latency (E.60 #19), and manages kiosk tokens for wall displays (UI-013). The collectors' trouble and the health
checks are on the Health page (E.45 #44). Devices, sites, regions and
interfaces are edited on their pages (E.54 #2). Accounts, the inventory file
and configuration are on the node with `vakr`, and the page says so. An
operator who opens this address is told the page is for admins; the API
refuses admin changes from operators anyway.
-->
<script lang="ts">
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import DisplaySettings from '#lib/components/DisplaySettings.svelte';
	import KioskTokens from '#lib/components/KioskTokens.svelte';
	import OperationsTable from '#lib/components/OperationsTable.svelte';
	import CollectorList from '#lib/inventory/CollectorList.svelte';
</script>

<svelte:head><title>Admin · vakr</title></svelte:head>

<h1>Admin</h1>
{#if !isAdmin()}
	<div class="notice t-message t-attention" role="alert" data-state="denied">
		<strong>Permission denied.</strong> This page is for admins. Your role can read every monitoring page.
	</div>
{:else}
	<ul>
		<li>
			<a href="/identity-reviews">Identity reviews</a>: map a renumbered interface to its history,
			or give it a new identity.
		</li>
		<li>Rediscovery: <em>Discover now</em> on a device's page walks it at once.</li>
		<li>
			<a href="/admin/keywords">Keywords</a>: which words in a description give an interface a tier,
			a tag or the WAN page.
		</li>
	</ul>
	<p class="muted">
		Accounts (<code>vakr user</code>), the inventory file (<code>/etc/vakr/inventory.toml</code> and
		<code>vakr inventory apply</code>), and configuration are managed on the node. Devices, sites,
		regions and interfaces are edited on their pages, except what the file or hirdir manages. Custom
		pages are made on the <a href="/dashboards">Dashboards</a> page, by operators too.
	</p>
	<p>Trouble and the health checks are on the <a href="/health">Health</a> page.</p>
	<CollectorList />
	<DisplaySettings />
	<OperationsTable />
	<KioskTokens />
{/if}
