import { describe, expect, it } from 'vitest';
import { formatClock, formatSeconds, fenAtPly, parseFenPieces, uciToMove } from './utils';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

describe('utils', () => {
  it('formats clocks', () => {
    expect(formatClock(null)).toBe('∞');
    expect(formatClock(65000)).toBe('1:05');
    expect(formatClock(5000)).toBe('5.0');
    expect(formatClock(0)).toBe('0.0');
    expect(formatClock(3723000)).toBe('1:02:03');
    expect(formatSeconds(250)).toBe('0.3s');
  });

  it('parses FEN pieces', () => {
    const pieces = parseFenPieces(START);
    expect(pieces.e1).toEqual({ type: 'k', color: 'w' });
    expect(pieces.d8).toEqual({ type: 'q', color: 'b' });
    expect(pieces.e4).toBeUndefined();
    expect(Object.keys(pieces)).toHaveLength(32);
  });

  it('replays UCI moves to a ply', () => {
    expect(fenAtPly(START, ['e2e4', 'e7e5'], 0)).toContain('w KQkq');
    const afterE4 = fenAtPly(START, ['e2e4', 'e7e5'], 1);
    expect(afterE4).toContain('4P3');
    expect(afterE4.split(' ')[1]).toBe('b');
    const afterE5 = fenAtPly(START, ['e2e4', 'e7e5'], 2);
    expect(afterE5).toContain('4p3');
    expect(afterE5.split(' ')[1]).toBe('w');
  });

  it('converts UCI strings to move objects', () => {
    expect(uciToMove('e2e4')).toEqual({ from: 'e2', to: 'e4', promotion: undefined });
    expect(uciToMove('a7a8q')).toEqual({ from: 'a7', to: 'a8', promotion: 'q' });
  });
});
