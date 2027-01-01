/**
 * Fresh seeded servers for each spec file, started by the Playwright worker that runs the
 * file (WEB-T01 to WEB-T12).
 *
 * A server is `python -m tests.e2e.serve`, run from the repository root: a real
 * `vakr api serve` on a freshly seeded SQLite install, on a loopback port the operating
 * system picks. It prints its address when it answers, and writes the seeded UUIDs to a
 * file in a new temporary folder, which is read once and deleted. Each spec file gets new
 * servers, so a file never sees what another file changed, whatever the order and the
 * worker. Runs from two checkouts can go side by side, since no port is fixed; two runs
 * from one checkout would share its report folders. The servers serve `web/build-e2e`, which
 * `make web-e2e` copies from `web/build`: `make check` can then build again while the tests
 * run. The passwords reach the servers
 * through the environment only. `VAKR_E2E_SERVER_LOG=1` shows the servers' logs; a
 * server that fails to start puts its last log lines in the error.
 *
 * @packageDocumentation
 */
import { spawn, type ChildProcess } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';

/** The seeded fleet's names and UUIDs. */
export interface Fixtures {
	scenario: string;
	anchor: string;
	devices: Record<string, string>;
	interfaces: Record<string, string>;
	collectors: Record<string, string>;
	sites: Record<string, string>;
	regions: Record<string, string>;
	tags: Record<string, string>;
	groups: Record<string, string>;
	reviews: string[];
}

/**
 * `normal` is the fleet; `no-telemetry` has no telemetry database (UI-014); in `hirdir` a part of the
 * fleet comes from hirdir (META-020); `campus` adds a site of 47 devices, a second collector that
 * gives data, and three days of ping rollups, so the usual delay is known (E.60); `groups` adds four
 * east and four west routers, and four internet circuits, one of which was down (E.82); `choice` adds
 * the routers for which a person chose who polls them (E.86, E.87).
 */
export type Scenario = 'normal' | 'no-telemetry' | 'hirdir' | 'campus' | 'groups' | 'choice';

/** A running server: its origin and its seeded fixtures. */
export interface Server {
	url: string;
	fixtures: Fixtures;
}

interface Running {
	server: Server;
	child: ChildProcess;
}

const READY_MS = 120_000;
const STOP_MS = 15_000;
const LOG_LINES = 20;

/**
 * Wait for the server's ready line. Its log goes to stderr when `VAKR_E2E_SERVER_LOG` is set,
 * and its last lines go into the error when it fails to start.
 *
 * @param child - The server process.
 * @param scenario - For the error message.
 * @returns The server's origin.
 */
function readyUrl(child: ChildProcess, scenario: Scenario): Promise<string> {
	const { stdout, stderr } = child;
	if (!stdout || !stderr) throw new Error('the test server needs pipes for its output');
	const last: string[] = [];
	// The readers go on after the ready line, so the pipes never fill.
	createInterface({ input: stderr }).on('line', (line) => {
		if (process.env['VAKR_E2E_SERVER_LOG']) process.stderr.write(`${line}\n`);
		last.push(line);
		if (last.length > LOG_LINES) last.shift();
	});
	return new Promise((resolve, reject) => {
		const fail = (why: string) =>
			reject(new Error(`the ${scenario} test server ${why}:\n${last.join('\n')}`));
		const timer = setTimeout(() => {
			child.kill('SIGTERM');
			fail(`did not start in ${READY_MS / 1000} s`);
		}, READY_MS);
		child.once('close', (code) => {
			clearTimeout(timer);
			fail(`exited with ${code}`);
		});
		createInterface({ input: stdout }).on('line', (line) => {
			const found = /ready on (http:\/\/\S+)/.exec(line);
			if (found?.[1]) {
				clearTimeout(timer);
				resolve(found[1]);
			}
		});
	});
}

/**
 * Start one server and wait until it answers.
 *
 * @param scenario - Which install to seed.
 * @returns The running server.
 */
async function start(scenario: Scenario): Promise<Running> {
	const folder = mkdtempSync(join(tmpdir(), 'vakr-e2e-fixtures-'));
	const out = join(folder, `${scenario}.json`);
	try {
		const child = spawn(
			'uv',
			['run', 'python', '-m', 'tests.e2e.serve', '--port', '0', '--web-dir', 'web/build-e2e',
				'--fixtures-out', out, '--scenario', scenario], // prettier-ignore
			{ cwd: '..', stdio: ['ignore', 'pipe', 'pipe'] }
		);
		const url = await readyUrl(child, scenario);
		const fixtures = JSON.parse(readFileSync(out, 'utf8')) as Fixtures;
		return { child, server: { url, fixtures } };
	} finally {
		rmSync(folder, { recursive: true, force: true });
	}
}

/**
 * Stop a server: SIGTERM, then SIGKILL after `STOP_MS`.
 *
 * @param child - The server process.
 */
function stop(child: ChildProcess): Promise<void> {
	if (child.exitCode !== null || child.signalCode !== null) return Promise.resolve();
	return new Promise((resolve) => {
		const timer = setTimeout(() => child.kill('SIGKILL'), STOP_MS);
		child.once('exit', () => {
			clearTimeout(timer);
			resolve();
		});
		child.kill('SIGTERM');
	});
}

/** One worker's servers: those of the spec file it runs now, started when a test asks. */
export class FileServers {
	private file = '';
	private readonly running = new Map<Scenario, Promise<Running>>();
	private readonly stopping: Promise<void>[] = [];

	/**
	 * The current file's server of a scenario; a new file stops the last file's servers.
	 *
	 * @param scenario - Which install.
	 * @param file - The spec file of the test that asks.
	 * @returns The server.
	 */
	async get(scenario: Scenario, file: string): Promise<Server> {
		if (file !== this.file) {
			this.retire();
			this.file = file;
		}
		let started = this.running.get(scenario);
		if (!started) {
			started = start(scenario);
			this.running.set(scenario, started);
		}
		return (await started).server;
	}

	/** Stop every server, and wait until they have stopped. */
	async close(): Promise<void> {
		this.retire();
		await Promise.all(this.stopping);
	}

	/** Stop the current file's servers without waiting: the next file's start meanwhile. */
	private retire(): void {
		for (const started of this.running.values()) {
			this.stopping.push(
				started.then(
					({ child }) => stop(child),
					() => undefined
				)
			);
		}
		this.running.clear();
	}
}
