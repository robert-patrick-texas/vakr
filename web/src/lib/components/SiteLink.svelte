<!--
@component
The name of a site as a link to its page, in a list, a table or a plot's words (UI-009, 12.1; Appendix E.62
#19).

Where the answer gives no ID, the site is found by its name and its region's path, which tell two sites of one
name apart (META-015). Until the sites are read, and on a wall display (UI-013), the name is plain text.

Example: `<SiteLink name={r.ref.site} region={r.ref.region} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { siteHref } from '#lib/links.ts';
	import { sitesQuery } from '#lib/query/reads-catalog.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import Link from './Link.svelte';

	interface Props {
		name: string | null | undefined;
		/** The path of its region; null where it has none. */
		region?: string | null | undefined;
		/** The site's UUID, where the answer has it. */
		id?: string | null;
		/** Stands for a missing name. */
		none?: string;
	}

	const { name, region = null, id, none = '—' }: Props = $props();
	const wall = inKiosk();
	const sites = createQuery(() => ({ ...sitesQuery(), enabled: !wall && !id && Boolean(name) }));
	const found = $derived(
		id ??
			sites.data?.items.find(
				(s) => s.name === name && (s.region?.path ?? null) === (region ?? null)
			)?.id ??
			null
	);
</script>

{#if name && found}<Link href={siteHref(found)}>{name}</Link>{:else}{name ?? none}{/if}
