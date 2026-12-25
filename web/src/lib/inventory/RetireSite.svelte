<!--
@component
"Retire site" and "Restore site" (META-009, E.37; admins only).

A site is retired only while no device names it, retired devices included
(the owner's decision of 2026-11-26); the page says how many do and links
to them, so they can be moved first. A device `inventory.toml` manages
moves only in the file, even when it is disabled.

Example: `<RetireSite {record} {onSaved} {onReload} />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { SiteRecordOut } from '#lib/api/types.ts';
	import { devicesHref } from '#lib/links.ts';
	import RetirePlace from './RetirePlace.svelte';

	interface Props {
		record: SiteRecordOut;
		onSaved: (answer: SiteRecordOut) => void;
		onReload: () => void;
	}

	const { record, onSaved, onReload }: Props = $props();
	const path = $derived({ site_uuid: record.id });
	const { version } = $derived(record);
	const retire = () =>
		unwrap(api.DELETE('/api/v1/sites/{site_uuid}', { params: { path, query: { version } } }));
	const restore = () =>
		unwrap(
			api.PATCH('/api/v1/sites/{site_uuid}', {
				params: { path },
				body: { version, retired: false }
			})
		);
</script>

{#snippet devices()}
	{some(record.devices, 'device')}
	{record.devices === 1 ? 'names' : 'name'} this site, retired ones included. Move {record.devices ===
	1
		? 'it'
		: 'them'} to another site first, then retire it. A device that inventory.toml manages, even a disabled
	one, moves only in that file.
	<a href={devicesHref({ site: record.id, include_retired: true })}>Show these devices</a>
{/snippet}

<RetirePlace
	noun="site"
	{record}
	held={record.devices > 0 ? devices : null}
	retired="This site is retired. No device can name it until you restore it."
	keeps="Retiring keeps the site's name, and no device can be given the site."
	{retire}
	{restore}
	{onSaved}
	{onReload}
/>
