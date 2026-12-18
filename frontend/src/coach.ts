import { api } from './api';
import type { MoveCategory, MoveCommentary, MoveQualityResult } from './types';

export interface CommentaryQualityPayload {
  classification?: MoveCategory | null;
  cp_loss?: number;
  accuracy?: number;
  eval_before?: { text?: string; raw_cp?: number; score_cp?: number | null; mate?: number | null };
  eval_after?: { text?: string; raw_cp?: number; score_cp?: number | null; mate?: number | null };
  best_move_san?: string | null;
  best_line_pv_san?: string[];
}

export interface CommentaryRequest {
  fen_before: string;
  uci: string;
  ply: number;
  move_number: number;
  side: 'white' | 'black';
  language: 'ru' | 'en';
  opening_name?: string | null;
  quality?: CommentaryQualityPayload;
}

export function qualityPayload(quality: MoveQualityResult): CommentaryQualityPayload {
  return {
    classification: quality.classification,
    cp_loss: quality.cp_loss,
    accuracy: quality.accuracy,
    eval_before: quality.eval_before,
    eval_after: quality.eval_after,
    best_move_san: quality.best_move_san,
    best_line_pv_san: quality.best_line?.pv_san?.slice(0, 8) || [],
  };
}

export function fetchMoveCommentary(request: CommentaryRequest): Promise<MoveCommentary> {
  return api.post<MoveCommentary>('/api/coach/commentary', request);
}

function firstSentence(text: string): string {
  const trimmed = text.trim();
  const match = trimmed.match(/^(.+?[.!?])(?:\s|$)/);
  return match ? match[1].trim() : trimmed;
}

function clipVoiceText(text: string, maxLength = 130): string {
  const cleaned = firstSentence(text).replace(/\s+/g, ' ');
  if (cleaned.length <= maxLength) return cleaned;
  const cut = cleaned.slice(0, maxLength);
  const lastSpace = cut.lastIndexOf(' ');
  return `${(lastSpace > 40 ? cut.slice(0, lastSpace) : cut).trim()}…`;
}

export function commentarySpeechText(
  comment: Pick<MoveCommentary, 'san' | 'strength' | 'prospects' | 'key_idea'>,
): string {
  return [
    `${comment.san}.`,
    clipVoiceText(comment.strength),
    clipVoiceText(comment.prospects),
    clipVoiceText(comment.key_idea),
  ]
    .filter(Boolean)
    .join(' ');
}
