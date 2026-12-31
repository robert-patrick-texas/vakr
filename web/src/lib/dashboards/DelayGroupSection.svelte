<!--
@component
The section "Delay of a group": the delay of up to eight devices, a line for each (UI-004, MPOS-008).

It names the devices for now, and draws nothing.

Example: `<DelayGroupSection {view} number={0} />`
-->
<script lang="ts">
	import type { SectionView } from '#lib/api/types.ts';

	interface Props {
		view: SectionView;
		/** Its place on the page, from 0. */
		number: number;
	}

	const { view, number }: Props = $props();
	const names = $derived((view.selection?.devices ?? []).map((d) => d.name));
</script>

<p class="muted" data-testid="group-delay-{number}">
	{names.length > 0 ? `The delay of ${names.join(', ')}.` : 'No device to draw.'}
</p>
