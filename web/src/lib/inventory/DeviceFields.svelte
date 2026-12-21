<!--
@component
The fields of the device form, each with its label and its note or problem (27.4, UI-011).

The one-device form shows them all, and the bulk add the ones every device
shares (E.45): one place for their labels, inputs, choices and notes. A
problem replaces the field's note; with `owner`, a field with no problem
says which file manages it (META-008).

Example: `<DeviceFields fields={['site', 'tags']} bind:draft problems={{}} />`
-->
<script module lang="ts">
	import { STATE_CHOICES, type DeviceDraft, type DeviceField as Field } from './edit-forms.ts';

	export const LABELS: Record<Field, string> = {
		name: 'Name',
		address: 'Poll address',
		site: 'Site',
		credential: 'SNMP credential',
		tags: 'Tags',
		groups: 'Groups',
		admin_state: 'Admin state',
		interval: 'Poll interval',
		discovery_interval: 'Rediscovery interval',
		reachability: 'Reachability',
		address_family: 'Address family',
		comment: 'Comment'
	};
	/** What each field takes; a form may say more about the state. */
	export const NOTES: Record<Field, string> = {
		name: 'Unique, retired devices included.',
		address: 'IP address or DNS name to poll; not one another device polls.',
		site: 'An existing site. The Sites page lists them.',
		credential: 'The SNMP credential’s name in the credentials file, never the community.',
		tags: 'Comma-separated; missing tags are created.',
		groups: 'Comma-separated; missing groups are created.',
		admin_state: 'Ping: ICMP only, no SNMP. Retire a device with “Retire device”.',
		interval: 'Poll interval override, such as 120s (30s to 1h); blank for the default.',
		discovery_interval: 'Rediscovery override, such as 24h (30s to 30d).',
		reachability: 'How ICMP gates SNMP; blank for the default.',
		address_family: 'For a DNS name with both families.',
		comment: 'Up to 4,096 characters.'
	};
	const CHOICES: Partial<Record<Field, readonly (readonly [string, string])[]>> = {
		admin_state: STATE_CHOICES,
		reachability: [
			['', 'Default'],
			['icmp_gated', 'ICMP gated'],
			['snmp_fallback', 'SNMP fallback'],
			['icmp_only', 'ICMP only'],
			['snmp_only', 'SNMP only']
		],
		address_family: [
			['', 'Either'],
			['ipv4', 'IPv4'],
			['ipv6', 'IPv6']
		]
	};
</script>

<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { credentialsQuery } from '#lib/query/reads-catalog.ts';
	import { credentialKind, kindOf } from './edit-forms.ts';
	import FormField from './FormField.svelte';

	interface Props {
		/** The fields to show, in order. */
		fields: readonly Field[];
		/** The inputs. */
		draft: DeviceDraft;
		/** The API's message for each refused field. */
		problems: Record<string, string>;
		/** Notes that replace the usual ones. */
		notes?: Partial<Record<Field, string>>;
		/** The file that manages the device, if one does. */
		owner?: string | null;
		/** Offer "Retired" too: the device is retired. */
		retired?: boolean;
	}

	let {
		fields,
		draft = $bindable(),
		problems,
		notes = {},
		owner = null,
		retired = false
	}: Props = $props();
	const options = filterOptions();
	const credentials = createQuery(() => ({
		...credentialsQuery(),
		enabled: fields.includes('credential')
	}));
	const known = $derived(credentials.data?.items ?? []);
	/** The chosen credential's version and level before the usual note (E.51). */
	const credentialNote = $derived.by(() => {
		const kind = credentialKind(known, draft.credential);
		return kind ? `${kind}. ${NOTES.credential}` : NOTES.credential;
	});

	/**
	 * The problem or ownership note of a field.
	 *
	 * @param field - The field.
	 * @returns The message, or `null`.
	 */
	function problem(field: Field): string | null {
		return problems[field] ?? (owner ? `Managed by ${owner}.` : null);
	}
</script>

{#each fields as field (field)}
	{const choices = $derived(CHOICES[field])}
	<FormField
		id="dev-{field}"
		label={LABELS[field]}
		note={notes[field] ?? (field === 'credential' ? credentialNote : NOTES[field])}
		problem={problem(field)}
	>
		{#if field === 'comment'}
			<textarea
				id="dev-comment"
				rows="2"
				maxlength="4096"
				aria-describedby="dev-comment-note"
				bind:value={draft.comment}></textarea>
		{:else if field === 'site' || choices}
			<select
				id="dev-{field}"
				aria-describedby="dev-{field}-note"
				aria-invalid={problems[field] ? 'true' : undefined}
				bind:value={draft[field]}
			>
				{#if field === 'site'}
					<option value="">No site</option>
					{#each options.value.sites.filter((s) => !s.retired) as s (s.id)}<option value={s.id}>
							{s.name}
						</option>{/each}
				{/if}
				{#each choices ?? [] as [value, text] (value)}<option {value}>{text}</option>{/each}
				{#if field === 'admin_state' && retired}
					<option value="retired">Retired</option>
				{/if}
			</select>
		{:else}
			<input
				id="dev-{field}"
				required={field === 'name' || field === 'address'}
				maxlength={field === 'tags' || field === 'groups' ? 4096 : 255}
				autocomplete="off"
				aria-describedby="dev-{field}-note"
				aria-invalid={problems[field] ? 'true' : undefined}
				list={field === 'credential' ? 'dev-credential-list' : undefined}
				bind:value={draft[field]}
			/>
			{#if field === 'credential'}
				<datalist id="dev-credential-list">
					{#each known as c (c.name)}<option value={c.name}>{kindOf(c)}</option>{/each}
				</datalist>
			{/if}
		{/if}
	</FormField>
{/each}
