<!--
@component
**Check now**: one ping and one SNMP read of some devices, from one collector or from every one, and
what each collector got (MPOS-011, ADR-042; Appendix E.85).

It changes nothing that vakr knows of a device. So it shows whether a collector could poll a device
before somebody turns that on. With one collector there is nothing to choose. The button keeps the focus
while a check runs (UI-011). What asks and follows
(`CheckRun`) loads with the first press, so a page that nobody checks from loads no script for it.

Example: `<CheckNow devices={selected} {collectors} many />`
-->
<script lang="ts">
	interface Props {
		/** Device UUIDs; the button works for 1 to 100. */
		devices: readonly string[];
		/** The collectors that can be asked, by UUID and position. */
		collectors: readonly { id: string; name: string }[];
		/** For ticked rows: the count stands on the button, and each answer names its device. */
		many?: boolean;
	}

	/** Devices that one request for a check may name (E.85). */
	const MAX = 100;

	const { devices, collectors, many = false }: Props = $props();
	/** One collector's UUID, or nothing for every one. */
	let from = $state('');
	/** What the last press asked for; a new one each time, so each press asks again. */
	let asked = $state.raw<{ devices: readonly string[]; collector: string | null } | null>(null);
	let busy = $state(false);

	/** Ask for the devices as they are ticked now. */
	function ask(): void {
		if (busy) return;
		busy = true;
		asked = { devices: [...devices], collector: from || null };
	}
</script>

<div class="check" data-testid="check-panel">
	<div class="row">
		{#if collectors.length > 1}
			<label>
				Check from
				<select bind:value={from}>
					<option value="">every collector</option>
					{#each collectors as c (c.id)}<option value={c.id}>{c.name}</option>{/each}
				</select>
			</label>
		{/if}
		<button
			type="button"
			disabled={devices.length === 0 || devices.length > MAX}
			aria-disabled={busy}
			onclick={ask}
		>
			Check now{many ? ` ${devices.length}` : ''}
		</button>
		<span class="muted">
			One ping and one SNMP read{many ? `, at most ${MAX} devices` : ''}. It changes nothing.
		</span>
	</div>
	{#key asked}
		{#if asked}
			{#await import('./CheckRun.svelte') then { default: CheckRun }}
				<CheckRun {...asked} {many} onEnd={() => (busy = false)} />
			{:catch}
				<p class="notice t-message t-attention" role="alert">
					Load failed: the check. Load the page again.
				</p>
			{/await}
		{/if}
	{/key}
</div>

<style>
	.check {
		margin: 0.5rem 0;
	}
	.row,
	label {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.8rem;
		align-items: center;
	}
	.muted {
		font-size: 0.85rem;
	}
</style>
