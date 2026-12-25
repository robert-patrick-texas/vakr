<!--
@component
Says that a new order waits while a person is in a list (UI-013; Appendix E.62 #12).

It stands below the list and in sight: above it, it would push the rows from under the pointer.

Example: `<OrderHeld {list} />`
-->
<script lang="ts">
	interface Props {
		/** The order that is held. */
		list: { waits: boolean; renew: () => void };
	}

	const { list }: Props = $props();
</script>

<p class="held" role="status" data-testid="order-held">
	{#if list.waits}
		<span class="t-panel">
			The order is held while you are in the list.
			<button type="button" onclick={list.renew}>Show the new order</button>
		</span>
	{/if}
</p>

<style>
	.held {
		position: sticky;
		bottom: 0.3rem;
		margin: 0;
		font-size: 0.87rem;
	}
	.held span {
		display: inline-block;
		margin-top: 0.3rem;
		padding: 0.2rem 0.6rem;
	}
	.held button {
		padding: 0.1rem 0.5rem;
	}
</style>
