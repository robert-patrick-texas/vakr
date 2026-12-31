/**
 * The Architect's examples of combined graphs, on the server `groups` (UI-004, Appendix E.82): four east
 * routers beside four west routers, and four internet circuits added up. One circuit was down for 50 minutes,
 * and the other three carried its traffic. The seed is `tests/e2e/groups.py`.
 *
 * @packageDocumentation
 */
import { section, type Body } from './pages-support.ts';
import type { Server } from './servers.ts';

/**
 * The four internet circuits; the third one was down.
 *
 * @param server - The server `groups`.
 * @returns Their UUIDs, in the order of the example.
 */
export function circuitsOf(server: Server): string[] {
	return ['east-rtr-01', 'east-rtr-02', 'west-rtr-01', 'west-rtr-02'].map((name) => {
		const id = server.fixtures.interfaces[`${name}/Gi0/0/0`];
		if (!id) throw new Error(`the seed has no circuit at ${name}`);
		return id;
	});
}

/**
 * The sections of the examples: `East` beside `West`, and `Internet` under them.
 *
 * @param circuits - The interfaces of the sum.
 * @returns The bodies.
 */
export function example(circuits: string[]): Body[] {
	const side = (title: string) =>
		section('group_delay', title, {
			width: 'half',
			devices: [{ by: 'pattern', text: `${title.toLowerCase()}-rtr-*`, without: false }]
		});
	return [
		side('East'),
		side('West'),
		section('combined', 'Internet', { look: 'all', interfaces: circuits })
	];
}
