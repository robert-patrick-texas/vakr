<!--
@component
The devices in trouble by name on a wall, one line to each (UI-013, UI-014; Appendix E.62 #2, #26).

Many devices of one site with the same fault are one line, as on the overview's page. A wall has no loss,
no delay and no strip, which need two more reads.

Example: `<WallNames view={answer} />`
-->
<script lang="ts">
	import DeviceName from '#lib/components/DeviceName.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { SiteBoardView } from '#lib/api/types.ts';
	import { sinceWords } from '#lib/format/since.ts';
	import { lineSince, troubleLines } from '#lib/sites/trouble.ts';
	import WallBlock from './WallBlock.svelte';

	interface Props {
		view: SiteBoardView;
	}

	const { view }: Props = $props();
	const lines = $derived(troubleLines(view.sites));
	const now = $derived(new Date(view.generated_at));
</script>

<WallBlock title="Needs attention" testid="wall-devices">
	{#if lines.length === 0}<p>Nothing needs attention.</p>{/if}
	<table class="density-compact">
		<caption class="sr-only">Devices that need attention, the worst first</caption>
		<thead class="sr-only">
			<tr>
				<th scope="col">State</th>
				<th scope="col">Device</th>
				<th scope="col">Site</th>
				<th scope="col">Since</th>
			</tr>
		</thead>
		<tbody>
			{#each lines as line (line.key)}
				<tr data-fit>
					<td>
						<StatusBadge
							small
							color={line.state.color as 'red'}
							icon={line.state.icon}
							label={line.state.label}
						/>
					</td>
					<td>
						{#if line.kind === 'device'}
							<DeviceName id={line.row.device_id} name={line.row.name} />
						{:else}
							<b>{line.count} {line.kind === 'rest' ? 'more' : 'devices'}</b>
						{/if}
					</td>
					<td>{line.kind === 'unknown' ? `at ${line.sites} sites` : line.site.name}</td>
					<td>{sinceWords(lineSince(line), masterZone(), now) ?? ''}</td>
				</tr>
			{/each}
		</tbody>
	</table>
</WallBlock>
