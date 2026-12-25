/**
 * An event in the parts of one narrow line: what happened first, then where, then why (12.2 item 7, UI-013;
 * Appendix E.62 #26).
 *
 * The API words an event for a line of its own: "hou-dc1-core-sw-01.example.net Gi0/0/3: went down: it lost its
 * link". A narrow block cuts the end of a line, and then "went down" and "came back" look the same.
 *
 * @packageDocumentation
 */
import type { EventFeed } from '#lib/api/types.ts';

/** One event of a feed. */
export type EventRow = EventFeed['rows'][number];

/** The parts of an event, in the order of the line. */
export interface EventParts {
	/** Such as `went down`. */
	what: string;
	/** The device's name; null for an event of vakr itself. */
	device: string | null;
	/** The port, or what else the event is about. */
	port: string;
	/** Such as `it lost its link`, or `after 12 min`. */
	why: string;
}

/**
 * Part an event.
 *
 * @param event - The event.
 * @returns Its parts, each in the API's own words.
 */
export function eventParts(event: EventRow): EventParts {
	const { subject, device_id: id, interface_id: portId } = event;
	const at = portId ? subject.indexOf(' ') : -1;
	let [device, port] = at < 0 ? [subject, ''] : [subject.slice(0, at), subject.slice(at + 1)];
	let { text } = event;
	if (event.kind === 'identity_review') {
		const [name = '', ...rest] = text.split(': ');
		if (rest.length > 0) [port, text] = [name, rest.join(': ')];
	}
	if (id === null) [device, port] = ['', subject];
	const [, what = text, why = ''] = /^(.*?)(?:: | (?=after |\())(.*)$/.exec(text) ?? [];
	return { what, device: device || null, port, why };
}
