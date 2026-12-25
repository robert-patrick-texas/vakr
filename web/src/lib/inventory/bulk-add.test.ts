/**
 * Unit tests of the bulk add box: separators, a header, quotes, IPv6, blank lines, the bound,
 * and the API's problems placed on their lines (META-010, E.45 #34).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { some, were } from '#lib/format/counts.ts';
import { MAX_DEVICES, cells, placeProblems, readBox } from './bulk-add.ts';

describe('E.45 #34: reading the box', () => {
	it('takes a tab, a comma or spaces between the name and the address', () => {
		expect(cells('core-1.example.net\t192.0.2.1')).toEqual(['core-1.example.net', '192.0.2.1']);
		expect(cells('core-1, 192.0.2.1')).toEqual(['core-1', '192.0.2.1']);
		expect(cells('  core-1    192.0.2.1  ')).toEqual(['core-1', '192.0.2.1']);
	});

	it('reads an IPv6 address as one cell', () => {
		expect(cells('edge-6 2001:db8::6')).toEqual(['edge-6', '2001:db8::6']);
		expect(cells('edge-6,2001:db8::6')).toEqual(['edge-6', '2001:db8::6']);
	});

	it('takes quotes, with a doubled quote inside, and drops a spreadsheet’s empty last columns', () => {
		expect(cells('"core 1","192.0.2.1"')).toEqual(['core 1', '192.0.2.1']);
		expect(cells('"a ""b"", c"\t192.0.2.1\t\t')).toEqual(['a "b", c', '192.0.2.1']);
	});

	it('skips blank lines and a header row, and numbers lines as the box does', () => {
		const box = readBox('Name\tPoll address\r\n\ncore-1\t192.0.2.1\r\n   \nedge-2\t2001:db8::2\n');
		expect(box.tooMany).toBe(false);
		expect(box.lines).toEqual([
			{ line: 3, name: 'core-1', address: '192.0.2.1', problem: null },
			{ line: 5, name: 'edge-2', address: '2001:db8::2', problem: null }
		]);
		expect(readBox('name,address').lines).toEqual([]);
		expect(readBox('core-1 192.0.2.1\nname address').lines[1]?.name).toBe('name'); // first line only
	});

	it('names a line with no address, no name, or too many cells', () => {
		const problems = readBox('core-1\n,192.0.2.2\na,192.0.2.3,x').lines.map((l) => l.problem);
		expect(problems).toEqual(['No address.', 'No name.', 'More than a name and an address.']);
	});

	it(`refuses more than ${MAX_DEVICES} lines before any request`, () => {
		const lines = (n: number) =>
			Array.from({ length: n }, (_, i) => `e${i} 192.0.2.${(i % 250) + 1}`).join('\n');
		expect(readBox(lines(MAX_DEVICES)).tooMany).toBe(false);
		expect(readBox(lines(MAX_DEVICES + 1)).tooMany).toBe(true);
	});
});

describe('META-010: the API’s problems in the box’s words', () => {
	it('counts in plain words', () => {
		expect([some(1, 'device'), some(2, 'device'), some(0, 'problem')]).toEqual([
			'1 device',
			'2 devices',
			'0 problems'
		]);
		expect([were(0), were(1), were(2)]).toEqual(['0 were', '1 was', '2 were']);
	});

	it('puts each problem on its line, beside its field, or on the whole list', () => {
		const sent = readBox('a 192.0.2.1\n\nb 192.0.2.2\na 192.0.2.3').lines;
		const placed = placeProblems(
			[
				{ field: 'body.site', message: "no site 'x'" },
				{ field: 'body.devices[2].name', message: 'device name already used by devices[0]' },
				{ field: 'body.devices[1].address', message: 'bad' },
				{ field: 'body', message: 'credential names not checked' }
			],
			sent
		);
		expect(placed.fields).toEqual({ site: "no site 'x'" });
		expect([...placed.lines]).toEqual([
			[4, ['device name already used by line 1']],
			[3, ['bad']]
		]);
		expect(placed.other).toEqual(['credential names not checked']);
	});
});
