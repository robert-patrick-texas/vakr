<!--
@component
Since when a device is Down, in a cell: the time over how long that is (UI-015; Appendix E.62 #3).

Only the start of an outage is stored (E.56 #11). So a device that is Down without a known start says
"not known", and any other state has a dash with that reason.

Example: `<SinceText at={row.status_since} down={true} now={new Date()} />`
-->
<script lang="ts">
	import { masterZone } from '#lib/api/session.svelte.ts';
	import { age, formatZoned, shortInstant } from '#lib/format/time.ts';

	interface Props {
		/** UTC ISO 8601 time; null when it is not known. */
		at: string | null;
		/** The device is Down, so a start would be stored if somebody had seen it. */
		down: boolean;
		now: Date;
	}

	const { at, down, now }: Props = $props();
	const seconds = $derived(at === null ? 0 : (now.getTime() - Date.parse(at)) / 1000);
</script>

{#if at !== null}
	<span class="line" title={formatZoned(at, masterZone())}>
		{shortInstant(at, masterZone(), now)}
	</span>
	<div class="muted small">{age(Math.max(0, seconds))}</div>
{:else if down}
	<span class="muted">not known</span>
{:else}
	<span class="muted" title="Only the start of an outage is stored">—</span>
{/if}

<style>
	.line {
		white-space: nowrap;
	}
	.small {
		font-size: 0.85em;
	}
</style>
