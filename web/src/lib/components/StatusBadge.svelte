<!--
@component
A status shown with colour, icon, and text together (12.8, UI-011, WEB-T09).

The colour follows 12.8: red is confirmed attention, amber degraded or
unknown, green fresh and healthy, gray administratively offline. The icon
is the API's shape for the meaning (✖, ▲, ?, ✔, ○, ◐), so the state still
reads in grayscale or for a colour-blind operator, and the label is the
accessible name: the icon is hidden from screen readers.

`narrow` is for the state column of a list (E.59 #5): "Down" stays as it is, a
degraded device shows its reason alone ("▲ packet loss") while a screen
reader hears "Degraded: packet loss", and what else the label says goes under it.

Example: `<StatusBadge color="red" icon="✖" label="Down" />`
-->
<script lang="ts">
	import type { StatusColor } from '#lib/api/types.ts';
	import { statusWords } from '#lib/format/status.ts';

	interface Props {
		/** 12.8 colour; never shown without the icon and label. */
		color: StatusColor;
		/** The API's icon glyph for this state. */
		icon: string;
		/** Operator text such as `Down` or `Unknown — collector degraded`. */
		label: string;
		/** Smaller, for dense tables and cards. */
		small?: boolean;
		/** Cut for the narrow state column of a list; small too. */
		narrow?: boolean;
	}

	const { color, icon, label, small = false, narrow = false }: Props = $props();
	const words = $derived(narrow ? statusWords({ color, label }) : null);
	/** Heard between the word and its reason, which stand on two lines. */
	const DASH = ' — ';
	/** The shared style's family of each 12.8 colour. */
	const FAMILY: Record<StatusColor, string> = {
		red: 't-error',
		amber: 't-attention',
		green: 't-good',
		gray: 't-neutral'
	};
</script>

<span
	class={['status t-badge', FAMILY[color], { small: small || narrow, narrow }]}
	data-status={color}
>
	<span class="icon" aria-hidden="true">{icon}</span>
	<span class="label">
		{#if words?.heard}<span class="sr-only">{words.heard}</span>{/if}{words?.word ?? label}
	</span>
</span>
{#if words?.why}<span class="sr-only">{DASH}</span><span class="why">{words.why}</span>{/if}

<style>
	.status {
		display: inline-flex;
		align-items: center;
		gap: 0.35em;
		padding: 0.05rem 0.55rem;
		font-weight: 600;
		white-space: nowrap;
	}
	.small {
		font-size: 0.85em;
		padding: 0 0.45rem;
	}
	/* A long reason, such as "packet loss and high latency", takes two lines, not a wider column. */
	.narrow {
		white-space: normal;
		max-width: 9.5rem;
	}
	.why {
		display: block;
		font-size: 0.85em;
		max-width: 9.5rem;
	}
	.icon {
		font-family: var(--font-body);
		line-height: 1;
	}
	.t-neutral {
		border-style: dashed;
	}
</style>
