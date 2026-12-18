import { Chess } from 'chess.js';
import type { Bilingual, Lang, Side } from './types';

export function bi(value: Bilingual | string | null | undefined, lang: Lang): string {
  if (!value) return '';
  if (typeof value === 'string') return value;
  return value[lang] || value.ru || value.en || '';
}

export function formatClock(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '∞';
  const total = Math.max(0, ms);
  if (total < 20000) {
    return (Math.floor(total / 100) / 10).toFixed(1);
  }
  const totalSeconds = Math.floor(total / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
  }
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

export function formatSeconds(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—';
  return `${(ms / 1000).toFixed(1)}s`;
}

export interface TimePreset {
  id: string;
  label: string;
  initial_ms: number | null;
  increment_ms: number;
}

export const TIME_PRESETS: TimePreset[] = [
  { id: 'unlimited', label: '∞', initial_ms: null, increment_ms: 0 },
  { id: '1+0', label: '1+0', initial_ms: 60000, increment_ms: 0 },
  { id: '3+2', label: '3+2', initial_ms: 180000, increment_ms: 2000 },
  { id: '5+0', label: '5+0', initial_ms: 300000, increment_ms: 0 },
  { id: '10+0', label: '10+0', initial_ms: 600000, increment_ms: 0 },
  { id: '15+10', label: '15+10', initial_ms: 900000, increment_ms: 10000 },
  { id: '30+0', label: '30+0', initial_ms: 1800000, increment_ms: 0 },
];

export function timeControlFromPreset(preset: TimePreset): { initial_ms: number | null; increment_ms: number; label: string } {
  return { initial_ms: preset.initial_ms, increment_ms: preset.increment_ms, label: preset.label };
}

export const ALL_SQUARES: string[] = (() => {
  const files = 'abcdefgh';
  const result: string[] = [];
  for (let rank = 8; rank >= 1; rank -= 1) {
    for (const file of files) result.push(`${file}${rank}`);
  }
  return result;
})();

export function fileRank(square: string): { file: number; rank: number } {
  return { file: square.charCodeAt(0) - 97, rank: Number(square[1]) };
}

export interface BoardPiece {
  type: 'p' | 'n' | 'b' | 'r' | 'q' | 'k';
  color: 'w' | 'b';
}

export function parseFenPieces(fen: string): Record<string, BoardPiece> {
  const map: Record<string, BoardPiece> = {};
  const placement = (fen || '').split(' ')[0] || '';
  const rows = placement.split('/');
  rows.forEach((row, rowIndex) => {
    let file = 0;
    for (const ch of row) {
      if (/[1-8]/.test(ch)) {
        file += Number(ch);
      } else {
        const square = `${'abcdefgh'[file]}${8 - rowIndex}`;
        const lower = ch.toLowerCase() as BoardPiece['type'];
        if ('pnbrqk'.includes(lower)) {
          map[square] = { type: lower, color: ch === lower ? 'b' : 'w' };
        }
        file += 1;
      }
    }
  });
  return map;
}

export function fenAtPly(startFen: string, movesUci: string[], ply: number): string {
  try {
    const chess = new Chess(startFen);
    for (let i = 0; i < Math.min(ply, movesUci.length); i += 1) {
      const uci = movesUci[i];
      const move = {
        from: uci.slice(0, 2),
        to: uci.slice(2, 4),
        promotion: uci.length > 4 ? uci.slice(4, 5) : undefined,
      };
      chess.move(move);
    }
    return chess.fen();
  } catch {
    return startFen;
  }
}

export function uciToMove(uci: string): { from: string; to: string; promotion?: string } {
  return {
    from: uci.slice(0, 2),
    to: uci.slice(2, 4),
    promotion: uci.length > 4 ? uci.slice(4, 5) : undefined,
  };
}

export function orientationSide(value: string | null | undefined, fallback: Side = 'white'): Side {
  return value === 'black' ? 'black' : value === 'white' ? 'white' : fallback;
}

export function resultText(result: string | null, lang: Lang): string {
  if (result === '1-0') return lang === 'ru' ? 'Победа белых' : 'White wins';
  if (result === '0-1') return lang === 'ru' ? 'Победа чёрных' : 'Black wins';
  if (result === '1/2-1/2') return lang === 'ru' ? 'Ничья' : 'Draw';
  return lang === 'ru' ? 'Партия не завершена' : 'Game in progress';
}

export function reasonText(reason: string | null, lang: Lang): string {
  const map: Record<string, Bilingual> = {
    checkmate: { ru: 'Мат', en: 'Checkmate' },
    stalemate: { ru: 'Пат', en: 'Stalemate' },
    insufficient_material: { ru: 'Недостаточно материала', en: 'Insufficient material' },
    seventyfive_moves: { ru: 'Правило 75 ходов', en: '75-move rule' },
    fivefold_repetition: { ru: 'Пятикратное повторение', en: 'Fivefold repetition' },
    threefold_repetition: { ru: 'Трёхкратное повторение', en: 'Threefold repetition' },
    fifty_moves: { ru: 'Правило 50 ходов', en: 'Fifty-move rule' },
    timeout: { ru: 'Время вышло', en: 'Timeout' },
    timeout_insufficient_material: { ru: 'Время вышло, но у соперника недостаточно материала — ничья', en: 'Timeout with insufficient material — draw' },
    resignation: { ru: 'Сдача', en: 'Resignation' },
    agreement: { ru: 'По соглашению сторон', en: 'By agreement' },
    objective_achieved: { ru: 'Цель упражнения достигнута', en: 'Training objective achieved' },
    objective_failed: { ru: 'Цель упражнения не достигнута', en: 'Training objective failed' },
    import: { ru: 'Импорт PGN', en: 'PGN import' },
  };
  if (reason && map[reason]) return bi(map[reason], lang);
  return reason || '';
}

export function modeText(mode: string, lang: Lang): string {
  const map: Record<string, Bilingual> = {
    bot: { ru: 'Против бота', en: 'vs Bot' },
    local: { ru: 'Локально', en: 'Local' },
    online: { ru: 'Онлайн', en: 'Online' },
    endgame: { ru: 'Эндшпиль', en: 'Endgame' },
    import: { ru: 'Импорт', en: 'Import' },
  };
  return bi(map[mode] || { ru: mode, en: mode }, lang);
}

export function goalText(goal: string, lang: Lang): string {
  const map: Record<string, Bilingual> = {
    checkmate: { ru: 'Поставить мат', en: 'Deliver checkmate' },
    promote: { ru: 'Провести пешку в ферзи', en: 'Promote a pawn' },
    win: { ru: 'Выиграть партию', en: 'Win the game' },
    draw: { ru: 'Сделать ничью', en: 'Achieve a draw' },
  };
  return bi(map[goal] || { ru: goal, en: goal }, lang);
}

export function dateText(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    return d.toLocaleString(lang === 'ru' ? 'ru-RU' : 'en-US', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}
