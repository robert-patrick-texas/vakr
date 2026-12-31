/**
 * The build's CSP manifest, the sizes of the pages, the announcer workaround, and the licence checks
 * (ADR-035 #13, #17; E.31; E.82; WEB-T10; SEC-017; UI-012).
 *
 * @packageDocumentation
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { initialFiles, inspectHtml, scriptHash } from './csp-manifest.js';
import { filesOf, pageProblems } from './page-budget.js';
import { stripAnnouncerStyle } from './vite-csp-announcer.ts';
import { packageOf } from './vite-bundled-packages.ts';
import {
	ALLOWED,
	BUNDLED,
	SHOWN_LIMIT,
	licenseAllowed,
	licenseProblems,
	shown
} from './check-licenses.js';

describe('csp-manifest', () => {
	it('hashes the exact inline script body as CSP does', () => {
		// sha256 of the empty string, base64.
		expect(scriptHash('')).toBe('sha256-47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=');
	});

	it('finds inline scripts but not external ones, and refuses inline styles and handlers', () => {
		const found = inspectHtml(
			'<script src="/a.js"></script><script>boot()</script><div style="x"></div><a onclick="y">'
		);
		expect(found.scripts).toEqual(['boot()']);
		expect(found.problems).toEqual(['a style attribute', 'an inline event handler']);
		expect(inspectHtml('<style>p{}</style>').problems).toEqual(['a <style> element']);
	});

	it('lists the files the page loads before the app runs', () => {
		const html =
			'<link href="/_app/immutable/a.js" rel="modulepreload"><link rel="stylesheet" href="/_app/immutable/b.css">' +
			'<link rel="icon" href="/favicon.svg"><script src="/themes/theme.js" data-key="k"></script>' +
			'<script>import("/_app/immutable/c.js")</script>';
		expect(initialFiles(html)).toEqual([
			'_app/immutable/a.js',
			'_app/immutable/b.css',
			'_app/immutable/c.js',
			'themes/theme.js'
		]);
	});
});

describe('page-budget', () => {
	const chunk = (file, imports = [], dynamicImports = []) => ({ file, imports, dynamicImports });
	const manifest = {
		page: chunk(
			'page.js',
			['shared'],
			[
				'chart',
				'src/lib/charts/echarts-timeline.ts',
				'src/lib/dashboards/CombinedSection.svelte',
				'src/lib/dashboards/DelayGroupSection.svelte'
			]
		),
		shared: chunk('shared.js', ['page']), // a circle, as modules may have
		chart: chunk('chart.js', ['engine', 'shared']),
		engine: chunk('engine.js'),
		style: chunk('style.css'),
		'src/lib/charts/echarts-timeline.ts': chunk('echarts.js', ['engine']),
		'src/lib/dashboards/CombinedSection.svelte': chunk('combined.js', ['engine']),
		'src/lib/dashboards/DelayGroupSection.svelte': chunk('delay.js', ['engine'])
	};

	it('E.82: counts each file once, with what a page may load later, but for ECharts and the sections of a group', () => {
		expect(filesOf(manifest, 'page').sort()).toEqual([
			'chart.js',
			'engine.js',
			'page.js',
			'shared.js'
		]);
		expect(filesOf(manifest, 'style')).toEqual([]);
		expect(() => filesOf(manifest, 'gone')).toThrow('no chunk gone');
	});

	it('E.82: names a page that is over, and one that the build does not have', () => {
		const budgets = { '/': 100, '/devices/': 100, '/gone/': 100 };
		expect(pageProblems({ '/': 100, '/devices/': 101 }, budgets)).toEqual([
			'the page /devices/ loads 101 B of script > 100',
			'the page /gone/ was not found'
		]);
	});
});

describe('vite-csp-announcer', () => {
	it('removes only the announcer style attribute', () => {
		const code = '<div id="svelte-announcer" aria-live="assertive" style="position: absolute">';
		expect(stripAnnouncerStyle(code)).toBe('<div id="svelte-announcer" aria-live="assertive">');
	});

	it('fails the build when SvelteKit changes the markup', () => {
		expect(() => stripAnnouncerStyle('<div id="other">')).toThrow(/review the CSP workaround/);
	});
});

describe('bundled packages and licences', () => {
	it('names the package of a module, nested copies included', () => {
		expect(packageOf('/w/node_modules/uplot/dist/uPlot.esm.js')).toBe('uplot');
		expect(packageOf('/w/node_modules/@tanstack/table-core/build/x.js?v=1')).toBe(
			'@tanstack/table-core'
		);
		expect(packageOf('/w/node_modules/svelte/node_modules/magic-string/x.js')).toBe('magic-string');
		expect(packageOf('/w/src/lib/links.ts')).toBeNull();
	});

	it('evaluates SPDX expressions', () => {
		expect(licenseAllowed('MIT', BUNDLED)).toBe(true);
		expect(licenseAllowed('(MIT OR CC0-1.0)', BUNDLED)).toBe(true);
		expect(licenseAllowed('MIT AND GPL-3.0-only', ALLOWED)).toBe(false);
		expect(licenseAllowed('MPL-2.0', ALLOWED)).toBe(true);
		expect(licenseAllowed('MPL-2.0', BUNDLED)).toBe(false);
		expect(licenseAllowed(undefined, ALLOWED)).toBe(false);
	});

	it('gives the answer tools/sbom gives to each case of the expression rule (QG-008)', () => {
		const url = new URL('../../tools/sbom/expression-cases.json', import.meta.url);
		const { accepted, cases } = JSON.parse(readFileSync(url, 'utf8'));
		for (const [expression, expected] of cases) {
			expect(licenseAllowed(expression, new Set(accepted)), String(expression)).toBe(expected);
		}
	});

	it('reads both lists from the one allow list of packaging/licenses.json (QG-008)', () => {
		expect(BUNDLED.has('PSF-2.0')).toBe(true);
		expect(ALLOWED.has('MPL-2.0')).toBe(true);
		expect(BUNDLED.has('MPL-2.0')).toBe(false);
	});

	it('refuses a copyleft package, a bundled MPL package, and a bundled package missing from copyright', () => {
		const lock = {
			packages: {
				'': {},
				'node_modules/a': { version: '1', license: 'MIT' },
				'node_modules/b': { version: '1', license: 'GPL-3.0-only', dev: true },
				'node_modules/c': { version: '1', license: 'MPL-2.0' }
			}
		};
		expect(licenseProblems(lock, ['a', 'c'], 'names a only')).toEqual([
			'b@1: licence GPL-3.0-only is not allowed',
			'c: licence MPL-2.0 may not be bundled',
			'c: bundled but not named in packaging/copyright'
		]);
	});
});

describe('licence messages', () => {
	it('shows a hostile name or licence on one line, cut as tools/sbom cuts it (SEC-017)', () => {
		const hostile = '\x1b]0;owned\x07' + 'X'.repeat(5000);
		const lock = { packages: { 'node_modules/evil': { version: '1.0.0', license: hostile } } };
		const [line] = licenseProblems(lock, [], '');
		expect(Array.from(line).some((ch) => ch.charCodeAt(0) < 32)).toBe(false);
		expect(line.length).toBeLessThan(SHOWN_LIMIT + 60);
		expect(line.startsWith('evil@1.0.0: licence ?]0;owned?XXX')).toBe(true);
		expect(shown('a\nb\xa0c d')).toBe('a?b?c d');
	});
});
