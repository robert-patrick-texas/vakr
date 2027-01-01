/**
 * Hold the script of the pages that people open all day to a size (Appendix E.82).
 *
 * E.31 bounds what loads before the app runs. This bounds what each of these pages loads in all: a
 * feature that only some pages have must not make the others slower. `csp-manifest.js` refuses a
 * build in which a page is over.
 *
 * A page's script is the initial files, its own module, and everything that these import, gzip. What a
 * page may load later (`import()`) counts too, but for what is `APART`. SvelteKit numbers the pages
 * anew with each new route, so a page is found by its file.
 *
 * @packageDocumentation
 */
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

const KIT = '.svelte-kit';

/**
 * What loads later and does not count: ECharts, which weighs more than a page (E.31), the three
 * sections that draw several subjects in one graph, which only a page with one of them loads, a check,
 * which loads when somebody asks for one (E.85), and what is in the box Collectors, which loads when
 * somebody opens it (E.88). Each has a chunk of its own.
 */
const APART = new Set([
	'src/lib/charts/echarts-timeline.ts',
	'src/lib/components/CheckRun.svelte',
	'src/lib/dashboards/BandsSection.svelte',
	'src/lib/dashboards/CombinedSection.svelte',
	'src/lib/dashboards/DelayGroupSection.svelte',
	'src/lib/inventory/CollectorRows.svelte'
]);

/**
 * The most that each page may load, gzip bytes of script: its size before combined graphs, and
 * 3 kB. A custom page gets 6 kB, for what the sections of a group add to its frame. Raise one here and in E.82
 * when a page grows for a good reason. The list of devices and the page of a device have their size before the
 * choice of a collector, and 3 kB (E.87, E.88).
 */
export const PAGE_BUDGETS = {
	'/': 129_777,
	'/devices/': 112_543,
	'/interfaces/': 114_768,
	'/devices/[id]/': 194_143,
	'/interfaces/[id]/': 155_457,
	'/dashboards/[id]/': 243_940
};

/**
 * List the script files of the chunks that a chunk loads, itself included.
 *
 * @param manifest - Vite's manifest: chunks by key, with their `imports` and `dynamicImports`.
 * @param key - The chunk to start from.
 * @returns Paths relative to the build root.
 */
export function filesOf(manifest, key) {
	const seen = new Set();
	const next = [key];
	while (next.length > 0) {
		const at = next.pop();
		if (seen.has(at) || APART.has(at)) continue;
		seen.add(at);
		const chunk = manifest[at];
		if (!chunk) throw new Error(`no chunk ${at} in the manifest`);
		next.push(...(chunk.imports ?? []), ...(chunk.dynamicImports ?? []));
	}
	return [...seen].map((k) => manifest[k].file).filter((file) => file.endsWith('.js'));
}

/**
 * Compare the pages with their budgets.
 *
 * @param sizes - Gzip bytes of script by page.
 * @param budgets - The most for each page.
 * @returns A problem for each page over its budget, and for each one that the build does not have.
 */
export function pageProblems(sizes, budgets = PAGE_BUDGETS) {
	return Object.entries(budgets).flatMap(([page, most]) => {
		const size = sizes[page];
		if (size === undefined) return [`the page ${page} was not found`];
		return size > most ? [`the page ${page} loads ${size} B of script > ${most}`] : [];
	});
}

/**
 * Measure the script of the pages that have a budget.
 *
 * @param root - The build directory.
 * @param initial - The files that load before the app runs (`initialFiles`).
 * @returns Gzip bytes by page.
 */
export function pageSizes(root, initial) {
	const manifest = JSON.parse(
		readFileSync(join(KIT, 'output', 'client', '.vite', 'manifest.json'), 'utf8')
	);
	const nodes = join(KIT, 'generated', 'build', 'client-optimized', 'nodes');
	const sources = readdirSync(nodes).map((n) => [n, readFileSync(join(nodes, n), 'utf8')]);
	const weights = new Map();
	const weigh = (file) => {
		if (!weights.has(file))
			weights.set(file, gzipSync(readFileSync(join(root, file)), { level: 9 }).length);
		return weights.get(file);
	};
	const sizes = {};
	for (const page of Object.keys(PAGE_BUDGETS)) {
		const node = sources.find(([, text]) => text.includes(`/src/routes${page}+page.svelte"`));
		if (!node) continue;
		const key = `${KIT}/generated/build/client-optimized/nodes/${node[0]}`;
		const own = filesOf(manifest, key);
		const files = new Set([...initial.filter((f) => f.endsWith('.js')), ...own]);
		sizes[page] = [...files].reduce((sum, file) => sum + weigh(file), 0);
	}
	return sizes;
}
