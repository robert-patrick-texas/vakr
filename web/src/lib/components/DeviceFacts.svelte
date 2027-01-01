<!--
@component
Every fact that the API gives of a device, with what its page names nowhere else: who manages it,
and each collector's own verdict, or that it is Off or only pings (12.4, UI-003, MPOS-008, MPOS-009,
WEB-T02; Appendix E.58 #3, E.86 #4).

Example: `<DeviceFacts detail={d} />`
-->
<script lang="ts">
	import type { DeviceAnswer } from '#lib/api/types.ts';
	import SourceLink from '#lib/inventory/SourceLink.svelte';
	import ReadingText from './ReadingText.svelte';
	import StatusBadge from './StatusBadge.svelte';

	interface Props {
		detail: DeviceAnswer;
	}

	const { detail: d }: Props = $props();
</script>

<dl class="facts many" data-testid="device-facts">
	{#each d.facts as fact, i (i)}
		<dt>{String(fact[0])}</dt>
		<dd><ReadingText reading={fact[1] as never} /></dd>
	{/each}
	{#if d.row.source}
		<dt>Managed by</dt>
		<dd data-testid="managed-by-source">
			{d.row.source}.
			<SourceLink kind={d.row.form} hid={d.row.hid}>Open it in {d.row.source}</SourceLink>
		</dd>
	{/if}
	<dt>Positions</dt>
	<dd>
		{#each d.row.positions as p (p.collector_id)}
			<div>
				{p.position}:
				{#if p.mode === 'off'}{p.status.label}{:else}
					{p.mode === 'ping' ? 'Ping only, ' : ''}
					<StatusBadge small color={p.status.color} icon={p.status.icon} label={p.status.label} />
					(<ReadingText reading={p.age} compact />)
				{/if}
			</div>
		{/each}
	</dd>
</dl>
{#each d.notes as n (n)}<p class="muted note">{n}</p>{/each}

<style>
	@media (min-width: 60rem) {
		.many {
			grid-template-columns: repeat(2, max-content minmax(0, 1fr));
		}
	}
	@media (min-width: 78rem) {
		.many {
			grid-template-columns: repeat(3, max-content minmax(0, 1fr));
		}
	}
	.note {
		margin: 0.4rem 0 0;
		font-size: 0.85rem;
	}
</style>
