<!--
@component
"Retire site" with a confirmation step, and "Restore site" (META-009, E.37; admins only).

Retiring is the soft delete: the site keeps its name, leaves the choice of
a device's site, and no device can name it until it is restored. It is
offered only while no device names the site, retired devices included (the
owner's decision of 2026-11-26); the page says how many do and links to
them, so they can be moved first. A device `inventory.toml` manages moves
only in the file, even when it is disabled. The API checks again and
refuses with 409 `refused`. The first button only asks; the second, which
names the site, sends `DELETE` with the version the page shows (DB-003). A
refusal is said in words and announced.

Example: `<RetireSite record={record} />`
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { createMutation, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { SiteRecordOut } from '#lib/api/types.ts';
	import { devicesHref } from '#lib/links.ts';
	import { refusalOf } from './edit-forms.ts';

	interface Props {
		record: SiteRecordOut;
	}

	const { record }: Props = $props();
	const client = useQueryClient();
	let asking = $state(false);
	let refused = $state<string | null>(null);

	/**
	 * Refresh what lists or picks sites, and this page's record.
	 */
	function refresh(): void {
		for (const key of ['catalog', 'site-record'])
			void client.invalidateQueries({ queryKey: [key] });
	}

	/**
	 * Say why a write was refused.
	 *
	 * @param error - What the request threw.
	 */
	function refuse(error: unknown): void {
		refused = refusalOf(error, 'site').summary;
		announce(refused);
	}

	const retire = createMutation(() => ({
		mutationFn: () =>
			unwrap(
				api.DELETE('/api/v1/sites/{site_uuid}', {
					params: { path: { site_uuid: record.id }, query: { version: record.version } }
				})
			),
		onSuccess: (answer: SiteRecordOut) => {
			refresh();
			announce(`Retired ${answer.name}.`);
			void goto('/sites');
		},
		onError: refuse
	}));
	const restore = createMutation(() => ({
		mutationFn: () =>
			unwrap(
				api.PATCH('/api/v1/sites/{site_uuid}', {
					params: { path: { site_uuid: record.id } },
					body: { version: record.version, retired: false }
				})
			),
		onSuccess: (answer: SiteRecordOut) => {
			refresh();
			announce(`Restored ${answer.name}.`);
		},
		onError: refuse
	}));
</script>

<section class="card" aria-labelledby="retire-h">
	<h2 id="retire-h">Retire</h2>
	{#if record.retired}
		<p>This site is retired. No device can name it until you restore it.</p>
		<button
			type="button"
			onclick={() => restore.mutate()}
			disabled={!record.editable || restore.isPending}
		>
			Restore site
		</button>
	{:else if record.devices > 0}
		<p data-testid="site-devices">
			{record.devices} device(s) name this site, retired ones included. Move them to another site first,
			then retire it. A device that inventory.toml manages, even a disabled one, moves only in that file.
			<a href={devicesHref({ site: record.id, include_retired: true })}>Show these devices</a>
		</p>
	{:else}
		<p>
			Retiring keeps the site's name, and no device can be given the site. You can restore it later.
		</p>
		{#if asking}
			<button type="button" onclick={() => retire.mutate()} disabled={retire.isPending}>
				Yes, retire {record.name}
			</button>
			<button type="button" onclick={() => (asking = false)}>Keep it</button>
		{:else}
			<button type="button" onclick={() => (asking = true)} disabled={!record.editable}>
				Retire site
			</button>
		{/if}
	{/if}
	{#if refused}<p class="notice notice-red" role="alert">{refused}</p>{/if}
</section>
