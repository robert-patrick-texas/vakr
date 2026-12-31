<!--
@component
The section "Combined interfaces": what two to twelve interfaces carry, added up (UI-004).

It names the interfaces of the sum for now, and draws nothing.

Example: `<CombinedSection {view} number={0} />`
-->
<script lang="ts">
	import type { SectionView } from '#lib/api/types.ts';

	interface Props {
		view: SectionView;
		/** Its place on the page, from 0. */
		number: number;
	}

	const { view, number }: Props = $props();
	const names = $derived(view.interfaces.map((r) => `${r.ref.device} ${r.ref.name}`));
</script>

<p class="muted" data-testid="combined-{number}">
	{names.length > 0 ? `The sum of ${names.join(', ')}.` : 'No interface to add up.'}
</p>
