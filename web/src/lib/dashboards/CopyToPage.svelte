<!--
@component
The button "Copy to a custom page" of a standard page (Appendix E.61 #18, E.63 #13; UI-004, SEC-006).

It opens the page editor on a copy with every section. Nothing is stored before the first Save, and
the standard page stays as it is. Only operators and admins see it, and nobody on a wall display.

Example: `<CopyToPage of="site" site={id} />`
-->
<script lang="ts">
	import { canEditPages } from '#lib/api/session.svelte.ts';
	import { query as qs } from '#lib/links.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';

	interface Props {
		of: 'overview' | 'site' | 'device';
		/** The site, for a site's page. */
		site?: string;
		/** The device that the copy opens for, for the device page. */
		device?: string;
	}

	const { of, site, device }: Props = $props();
	const wall = inKiosk();
</script>

{#if canEditPages() && !wall}
	<a class="t-button copy" href="/dashboards/new{qs({ copy: of, site, device })}">
		Copy to a custom page
	</a>
{/if}

<style>
	.copy {
		padding: 0.2rem 0.6rem;
	}
</style>
