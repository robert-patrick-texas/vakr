<!--
@component
The ping of each device of a group from one collector, a thin strip for each, on the time axis of the
delay graph above them (Appendix E.79; ICMP-009, MPOS-008, invariant 2).

A line that stops in the graph says nothing of the reason. The strip shows it: no answer, or not measured.
The words name only the devices with something to say, each with the newest stretch, and lead to them.

Example: `<GroupStrips {group} {silent} window={view.window} zone="UTC" />`
-->
<script lang="ts">
	import type { WindowView } from '#lib/api/types.ts';
	import DeviceName from '#lib/components/DeviceName.svelte';
	import { plotName } from '#lib/plots/plot-names.svelte.ts';
	import type { GroupDelay, Member } from './group-delay.ts';
	import { stepText, stripWords, type Strip } from './ping.ts';
	import { PLOT_RIGHT, timeSpan } from './plot-area.ts';
	import { plotRoom } from './plot-room.ts';
	import StripBoard from './StripBoard.svelte';
	import { stripNames } from './strip-names.ts';

	interface Props {
		group: GroupDelay;
		/** The devices without any reading in the window. */
		silent: Pick<Member, 'id' | 'whole'>[];
		/** Some devices have no strip and no words here, because they could not be read. */
		unread?: boolean;
		window: WindowView;
		zone: string;
	}

	const { group, silent, unread = false, window, zone }: Props = $props();
	/** The room of a name at the left of its strip, in the letters that `stripNames` measures. */
	const NAME = 52;
	const room = plotRoom();
	const span = $derived(timeSpan(window));
	/** Without the domain that every name of the page has. */
	const names = $derived(stripNames(group.lines.map((l) => plotName(l.whole)), NAME)); // prettier-ignore
	const strips = $derived(
		group.lines.map((l, i): Strip & { whole: string; line: string } => {
			const { stretches, lost: loss, whole } = l;
			const input = { loss, stretches, zone, end: span[1], live: window.preset !== null };
			return {
				key: l.id,
				name: names[i] ?? whole,
				whole,
				stretches,
				steps: stepText(loss) !== null,
				says: `Ping of ${whole}. ${stripWords(input, 'whole')}`,
				line: stretches.every((s) => s.state === 'answered') ? '' : stripWords(input, 'first')
			};
		})
	);
	const said = $derived([
		...strips.filter((s) => s.line),
		...silent.map(({ id, whole }) => ({ key: id, whole, line: 'Not measured in this window.' }))
	]);
</script>

<div class="group">
	<StripBoard {strips} {span} lossAxis={room() > PLOT_RIGHT}>
		{#each said as s (s.key)}
			<span><DeviceName id={s.key} name={s.whole} />: {s.line}</span>
		{:else}
			{unread ? 'The others answered every poll.' : 'Every poll answered.'}
		{/each}
	</StripBoard>
</div>

<style>
	/* The words of several devices need room: in a narrow place the key goes under them. */
	.group :global(.head p) {
		flex-basis: 18rem;
	}
</style>
