/**
 * The volumes that add up: two collectors one after the other, and never at one time (MPOS-008, MPOS-T10).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import { oneAfterAnother } from './volume.ts';

const from = (who: string, start: number, end: number) => ({
	who,
	start: new Date(start * 60_000).toISOString(),
	end: new Date(end * 60_000).toISOString()
});
const names = (...all: ReturnType<typeof from>[]) => oneAfterAnother(all).map((p) => p.who);

it('adds up the collectors of the two sides of a change, and counts no time twice', () => {
	expect(names(from('west', 30, 60), from('east', 0, 30))).toEqual(['west', 'east']);
	expect(names(from('east', 0, 60), from('west', 0, 60))).toEqual(['east']);
	expect(names(from('west', 20, 60), from('east', 0, 30))).toEqual(['west']);
	expect(names()).toEqual([]);
});
