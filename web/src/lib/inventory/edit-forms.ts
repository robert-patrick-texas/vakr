/**
 * Drafts and change bodies of the device form, and the refusals of every inventory form
 * (27.4, META-008, DB-003).
 *
 * A draft is what the form's inputs hold: text, with lists typed as
 * comma-separated names and the site by its UUID. A create body leaves blank fields out; a change
 * body (`PATCH`) carries the version the form opened and only the fields
 * the admin changed, with `null` for a field emptied, so a field nobody
 * touched never counts as a change to a record a file manages.
 *
 * `refusalOf` turns an API refusal into the form's words: one summary, and
 * a message per field taken from the envelope's `fields` (`body.address`):
 * the file's rules (422), a field `inventory.toml` manages (409
 * `managed_by_file`, naming the file), someone else's newer save (409
 * `conflict`), and a peer node's refusal naming its primary (409
 * `peer_read_only`, MPOS-003).
 *
 * @example
 * ```ts
 * toDevicePatch({ ...draft, comment: 'lab' }, draft, 3); // { version: 3, comment: 'lab' }
 * ```
 *
 * @packageDocumentation
 */
import { ApiFailure, describeFailure } from '#lib/api/errors.ts';
import { ADMIN_STATE_LABELS } from '#lib/state/filters.ts';
import type { CredentialOut, DeviceCreate, DevicePatch, DeviceRecordOut } from '#lib/api/types.ts';
import { createBody, patchBody } from './bodies.ts';

export const DEVICE_FIELDS = [
	'name',
	'address',
	'site',
	'credential',
	'tags',
	'groups',
	'admin_state',
	'interval',
	'discovery_interval',
	'reachability',
	'address_family',
	'comment'
] as const;
export type DeviceField = (typeof DEVICE_FIELDS)[number];
/** The states a person sets, each a one-word label; retiring is its own action (E.44). */
export const STATE_CHOICES = (['enabled', 'maintenance', 'ping', 'disabled'] as const).map(
	(s) => [s, ADMIN_STATE_LABELS[s]] as const
);
/** A state a person sets. */
export type SettableState = (typeof STATE_CHOICES)[number][0];
/** The device form's inputs, all text. */
export type DeviceDraft = Record<DeviceField, string>;

/**
 * Name a credential's SNMP version, and SNMPv3's security level, never a secret (E.51).
 *
 * @param credential - One credential the API lists.
 * @returns Such as `SNMPv3, authPriv` or `SNMPv2c`.
 */
export function kindOf(credential: CredentialOut): string {
	const level = credential.security_level ?? 'noAuthNoPriv';
	return credential.version === '3' ? `SNMPv3, ${level}` : 'SNMPv2c';
}

/**
 * Name the kind of the credential the form holds.
 *
 * @param credentials - The credentials the API lists.
 * @param name - The name the form holds.
 * @returns As `kindOf`; `null` for a name the list lacks.
 */
export function credentialKind(credentials: readonly CredentialOut[], name: string): string | null {
	const found = credentials.find((c) => c.name === name.trim());
	return found ? kindOf(found) : null;
}

/** What a refused save means for the form. */
export interface Refusal {
	summary: string;
	fields: Record<string, string>;
	conflict: boolean;
}

/**
 * A blank device: enabled, everything else unset.
 *
 * @returns The draft.
 */
export function emptyDevice(): DeviceDraft {
	const draft = Object.fromEntries(DEVICE_FIELDS.map((f) => [f, ''])) as DeviceDraft;
	draft.admin_state = 'enabled';
	return draft;
}

/**
 * The draft of a stored device.
 *
 * @param r - The record.
 * @returns The draft.
 */
export function deviceDraft(r: DeviceRecordOut): DeviceDraft {
	return {
		name: r.name,
		address: r.address,
		site: r.site_id ?? '',
		credential: r.credential ?? '',
		tags: r.tags.join(', '),
		groups: r.groups.join(', '),
		admin_state: r.own_admin_state, // an edit sets vakr's own; hirdir may be stricter (E.43)
		interval: r.interval ?? '',
		discovery_interval: r.discovery_interval ?? '',
		reachability: r.reachability ?? '',
		address_family: r.address_family ?? '',
		comment: r.comment
	};
}

/**
 * The body that creates a device: blank fields are left out.
 *
 * @param d - The draft.
 * @returns The `POST /api/v1/devices` body.
 */
export function toDeviceCreate(d: DeviceDraft): DeviceCreate {
	return createBody<DeviceCreate>(DEVICE_FIELDS, d);
}

/**
 * The body that changes a device: the version and every field the admin changed.
 *
 * @param d - The draft now.
 * @param before - The draft as the form opened it.
 * @param version - The version the form opened (DB-003).
 * @returns The `PATCH` body.
 */
export function toDevicePatch(d: DeviceDraft, before: DeviceDraft, version: number): DevicePatch {
	return patchBody<DevicePatch>(DEVICE_FIELDS, d, before, version);
}

/**
 * Make a sentence of an API message, such as `region North still holds 1 site(s)`.
 *
 * @param text - The message.
 * @returns It, with a capital first letter.
 */
export function sentence(text: string): string {
	return `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
}

/**
 * Explain a refused save in the form's words.
 *
 * @param error - What the request threw.
 * @param noun - What the form edits, such as `device`.
 * @returns The summary, to stand after "Not saved.", and a message per field.
 */
export function refusalOf(error: unknown, noun: string): Refusal {
	if (!(error instanceof ApiFailure))
		return { summary: 'Saving failed.', fields: {}, conflict: false };
	const fields: Record<string, string> = {};
	for (const f of error.fields) fields[f.field.replace(/^body\./, '')] = f.message;
	if (error.code === 'managed_by_file') {
		for (const [key, text] of Object.entries(fields)) {
			fields[key] = `${sentence(text)}: change it there.`;
		}
		return { summary: sentence(error.message), fields, conflict: false };
	}
	if (error.code === 'conflict' && /changed by someone else/.test(error.message)) {
		const summary = `Someone changed this ${noun} since you opened it. Reload to see their version, then apply your change again.`;
		return { summary, fields: {}, conflict: true };
	}
	if (error.code === 'peer_read_only' || error.kind === 'conflict') {
		return { summary: sentence(error.message), fields, conflict: false };
	}
	if (error.kind === 'invalid') {
		const summary = Object.keys(fields).length
			? 'Correct the fields marked below.'
			: sentence(error.message);
		return { summary, fields, conflict: false };
	}
	if (error.kind === 'forbidden') {
		return { summary: `Only an admin can change this ${noun}.`, fields: {}, conflict: false };
	}
	return { summary: describeFailure(error).detail, fields: {}, conflict: false };
}
