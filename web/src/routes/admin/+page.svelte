<!--
@component
Admin tasks available in the web UI (12.1 "Admin", admin only).

In this release the admin changes through the API are the identity
review decision, manual rediscovery (on each device's page; the newest
operations are listed here, DISC-003), and kiosk tokens for wall
displays (UI-013). The collectors' trouble and the health checks are on
the Health page (E.45 #44). Everything else an admin does (accounts, inventory,
configuration) is on the node with `vakr`, and the page says where. An
operator who opens this address is told the page is for admins; the API
refuses admin changes from operators anyway.
-->
<script lang="ts">
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import KioskTokens from '#lib/components/KioskTokens.svelte';
	import OperationsTable from '#lib/components/OperationsTable.svelte';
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
		<li>Rediscovery: <em>Rediscover now</em> on a device's page walks it at once.</li>
		<li>
			<a href="/admin/keywords">Keywords</a>: which words in a description give an interface a tier,
			a tag or the WAN page.
		</li>
	</ul>
	<p class="muted">
		Accounts (<code>vakr user</code>), inventory (<code>/etc/vakr/inventory.toml</code> and
		<code>vakr inventory apply</code>), and configuration are managed on the node; metadata editing
		is not in this release. Custom dashboards are built on the <a href="/dashboards">dashboards</a>
		page.
	</p>
	<p>Trouble and the health checks are on the <a href="/health">Health</a> page.</p>
	<OperationsTable />
	<KioskTokens />
{/if}
