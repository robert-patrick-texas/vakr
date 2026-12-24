<!--
@component
The chosen devices as squares by site, the sites with trouble first (Appendix E.63 #4; UI-011,
WEB-T09, MPOS-007).

A device in trouble is a square with the sign of its state; one that is well has none. The state is the server's,
merged over the positions. Each square is a link with its name and state in words.

Example: `<Squares devices={selection.devices} />`
-->
<script lang="ts">
	import type { DeviceRef } from '#lib/api/types.ts';
	import Link from '#lib/components/Link.svelte';
	import { deviceHref, devicesHref } from '#lib/links.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';

	interface Props {
		devices: DeviceRef[];
	}

	const { devices }: Props = $props();
	const kiosk = inKiosk();
	/** The shared style's family of each colour of a state, as `StatusBadge` has it. */
	const FAMILY = { red: 't-error', amber: 't-attention', green: 't-good', gray: 't-neutral' };
	const inTrouble = (d: DeviceRef) => d.status?.bucket === 'attention';
	const sites = $derived(
		[...Map.groupBy(devices, (d) => d.site_id ?? '')].map(([id, list]) => ({
			id,
			name: list[0]?.site ?? 'No site',
			list,
			trouble: list.filter(inTrouble).length
		}))
	);
	const words = (d: DeviceRef) => `${d.name}, ${d.status?.label ?? 'state not known'}`;
</script>

<div class="board">
	{#each sites as s (s.id)}
		<section class="site" aria-label="{s.name}, {s.trouble} of {s.list.length} need attention">
			<p>
				{#if s.id}<Link href={devicesHref({ site: s.id })}>{s.name}</Link>{:else}{s.name}{/if}
				<span class="muted">
					{s.trouble > 0 ? `${s.trouble} of ${s.list.length}` : s.list.length}
				</span>
			</p>
			<ul>
				{#each s.list as d (d.device_id)}
					<li>
						<a
							class={['square t-badge', FAMILY[d.status?.color ?? 'gray']]}
							href={kiosk ? undefined : deviceHref(d.device_id)}
							role={kiosk ? 'img' : undefined}
							aria-label={words(d)}
							title={words(d)}
						>
							{inTrouble(d) || d.status?.color === 'gray' ? (d.status?.icon ?? '?') : ''}
						</a>
					</li>
				{/each}
			</ul>
		</section>
	{/each}
</div>

<style>
	.board {
		display: flex;
		flex-wrap: wrap;
		gap: 0.6rem 1.4rem;
	}
	p {
		margin: 0;
		font-size: 0.87rem;
	}
	ul {
		display: flex;
		flex-wrap: wrap;
		gap: 2px;
		align-items: center;
		max-width: 21rem;
		margin: 0.2rem 0 0;
		padding: 0;
		list-style: none;
	}
	.square {
		display: grid;
		place-items: center;
		width: 24px;
		height: 24px;
		padding: 0;
		border-radius: 4px;
		font-size: 0.8rem;
		line-height: 1;
		text-decoration: none;
	}
	/* A dashed edge: nobody watches it now. */
	.t-neutral {
		border-style: dashed;
	}
</style>
