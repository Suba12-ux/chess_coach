import { useEffect, useMemo, useState } from 'react';
import { Chess } from 'chess.js';
import { Piece } from './Pieces';
import { ALL_SQUARES, fileRank, parseFenPieces, type BoardPiece } from '../utils';
import { useI18n } from '../i18n';
import type { Side } from '../types';

export interface BoardArrow {
  from: string;
  to: string;
  color?: 'green' | 'red' | 'blue' | 'orange';
}

export interface BoardProps {
  fen: string;
  orientation?: Side;
  lastMove?: { from: string; to: string } | null;
  interactive?: boolean;
  legalMoves?: string[] | null;
  onMove?: (move: { from: string; to: string; promotion?: string }) => void;
  arrows?: BoardArrow[];
  circles?: string[];
  hintSquares?: string[];
  showCoordinates?: boolean;
  legalHighlight?: boolean;
  autoPromote?: boolean;
  size?: 'normal' | 'small';
}

interface TargetInfo {
  capture: boolean;
  promotion: boolean;
}

function colorName(letter: 'w' | 'b'): 'white' | 'black' {
  return letter === 'w' ? 'white' : 'black';
}

export default function Board({
  fen,
  orientation = 'white',
  lastMove = null,
  interactive = false,
  legalMoves = null,
  onMove,
  arrows = [],
  circles = [],
  hintSquares = [],
  showCoordinates = true,
  legalHighlight = true,
  autoPromote = false,
  size = 'normal',
}: BoardProps) {
  const { t } = useI18n();
  const [selected, setSelected] = useState<string | null>(null);
  const [promotion, setPromotion] = useState<{ from: string; to: string; color: 'w' | 'b' } | null>(null);

  useEffect(() => {
    setSelected(null);
    setPromotion(null);
  }, [fen]);

  const pieces = useMemo(() => parseFenPieces(fen), [fen]);
  const turnLetter = useMemo<'w' | 'b'>(() => {
    const parts = (fen || '').split(' ');
    return parts[1] === 'b' ? 'b' : 'w';
  }, [fen]);

  const chess = useMemo(() => {
    try {
      return new Chess(fen);
    } catch {
      return null;
    }
  }, [fen]);
  void chess;

  const inCheckSquare = useMemo(() => {
    if (!chess) return null;
    try {
      const check = typeof chess.isCheck === 'function' ? chess.isCheck() : false;
      if (!check) return null;
      for (const [square, piece] of Object.entries(pieces)) {
        if (piece.type === 'k' && piece.color === turnLetter) return square;
      }
    } catch {
      return null;
    }
    return null;
  }, [chess, pieces, turnLetter]);

  const targets = useMemo<Record<string, TargetInfo>>(() => {
    if (!selected) return {};
    const result: Record<string, TargetInfo> = {};
    if (legalMoves && legalMoves.length > 0) {
      for (const uci of legalMoves) {
        if (uci.slice(0, 2) !== selected) continue;
        const to = uci.slice(2, 4);
        const promotion = uci.length > 4;
        result[to] = { capture: Boolean(pieces[to]) || result[to]?.capture || false, promotion: result[to]?.promotion || promotion };
      }
      return result;
    }
    if (!chess) return result;
    try {
      const raw = chess.moves({ square: selected as never, verbose: true }) as unknown as {
        to: string;
        promotion?: string;
        flags?: string;
      }[];
      for (const move of raw) {
        const ep = Boolean(move.flags && move.flags.includes('e'));
        result[move.to] = {
          capture: Boolean(pieces[move.to]) || ep || result[move.to]?.capture || false,
          promotion: Boolean(move.promotion) || result[move.to]?.promotion || false,
        };
      }
    } catch {
      return result;
    }
    return result;
  }, [selected, legalMoves, chess, pieces]);

  function canInteractWith(square: string): boolean {
    if (!interactive || promotion) return false;
    const piece = pieces[square];
    return Boolean(piece && piece.color === turnLetter);
  }

  function emitMove(from: string, to: string, promo?: string) {
    setSelected(null);
    setPromotion(null);
    onMove?.(promo ? { from, to, promotion: promo } : { from, to });
  }

  function attemptMove(to: string) {
    if (!selected || !targets[to]) {
      setSelected(null);
      return;
    }
    const info = targets[to];
    const movingPiece = pieces[selected];
    const { rank } = fileRank(to);
    const needsPromotion = info.promotion || (movingPiece?.type === 'p' && (rank === 8 || rank === 1));
    if (needsPromotion) {
      if (autoPromote) {
        emitMove(selected, to, 'q');
      } else {
        setPromotion({ from: selected, to, color: movingPiece?.color || turnLetter });
      }
      return;
    }
    emitMove(selected, to);
  }

  function handleSquareClick(square: string) {
    if (!interactive || promotion) return;
    if (selected && targets[square]) {
      attemptMove(square);
      return;
    }
    if (canInteractWith(square)) {
      setSelected(square === selected ? null : square);
    } else {
      setSelected(null);
    }
  }

  const files = 'abcdefgh';
  const displaySquares: { square: string; row: number; col: number; light: boolean }[] = [];
  for (let row = 0; row < 8; row += 1) {
    for (let col = 0; col < 8; col += 1) {
      let fileIndex: number;
      let rank: number;
      if (orientation === 'white') {
        fileIndex = col;
        rank = 8 - row;
      } else {
        fileIndex = 7 - col;
        rank = row + 1;
      }
      const square = `${files[fileIndex]}${rank}`;
      displaySquares.push({ square, row, col, light: (fileIndex + rank) % 2 === 1 });
    }
  }

  function squareCenter(square: string): { x: number; y: number } {
    const { file, rank } = fileRank(square);
    const col = orientation === 'white' ? file : 7 - file;
    const row = orientation === 'white' ? 8 - rank : rank - 1;
    return { x: col + 0.5, y: row + 0.5 };
  }

  const arrowColors: Record<string, string> = {
    green: '#7ab55c',
    red: '#d64f4f',
    blue: '#5b8def',
    orange: '#e6912c',
  };

  return (
    <div className={`board-shell board-shell--${size}`}>
      <div className={`board board-theme board-orientation-${orientation}`}>
        {displaySquares.map(({ square, row, col, light }) => {
          const piece = pieces[square];
          const isSelected = selected === square;
          const isLast = lastMove && (lastMove.from === square || lastMove.to === square);
          const target = targets[square];
          const isHint = hintSquares.includes(square);
          const showFile = showCoordinates && row === 7;
          const showRank = showCoordinates && col === 0;
          const classes = [
            'square',
            light ? 'square-light' : 'square-dark',
            isSelected ? 'square-selected' : '',
            isLast ? 'square-last' : '',
            inCheckSquare === square ? 'square-check' : '',
            isHint ? 'square-hint' : '',
            target && legalHighlight ? (target.capture ? 'square-capture' : 'square-legal') : '',
          ].filter(Boolean).join(' ');
          return (
            <div
              key={square}
              className={classes}
              data-square={square}
              onClick={() => handleSquareClick(square)}
              onDragOver={(event) => {
                if (selected) event.preventDefault();
              }}
              onDrop={(event) => {
                event.preventDefault();
                if (selected) attemptMove(square);
              }}
            >
              {piece && (
                <div
                  className={`piece ${canInteractWith(square) ? 'piece-draggable' : ''}`}
                  draggable={canInteractWith(square)}
                  onDragStart={(event) => {
                    event.dataTransfer.setData('text/plain', square);
                    event.dataTransfer.effectAllowed = 'move';
                    setSelected(square);
                  }}
                  onDragEnd={() => setSelected(null)}
                >
                  <Piece type={piece.type} color={piece.color} />
                </div>
              )}
              {target && legalHighlight && !target.capture && <span className="legal-dot" />}
              {target && legalHighlight && target.capture && <span className="legal-capture-ring" />}
              {showFile && <span className="coord coord-file">{square[0]}</span>}
              {showRank && <span className="coord coord-rank">{square[1]}</span>}
            </div>
          );
        })}

        {(arrows.length > 0 || circles.length > 0) && (
          <svg className="board-overlay" viewBox="0 0 8 8" preserveAspectRatio="none">
            {circles.map((sq, index) => {
              const center = squareCenter(sq);
              return (
                <circle
                  key={`${sq}-${index}`}
                  cx={center.x}
                  cy={center.y}
                  r="0.42"
                  fill="none"
                  stroke="#e6912c"
                  strokeWidth="0.09"
                  opacity="0.9"
                />
              );
            })}
            {arrows.map((arrow, index) => {
              const from = squareCenter(arrow.from);
              const to = squareCenter(arrow.to);
              const dx = to.x - from.x;
              const dy = to.y - from.y;
              const length = Math.hypot(dx, dy) || 1;
              const ux = dx / length;
              const uy = dy / length;
              const endX = to.x - ux * 0.25;
              const endY = to.y - uy * 0.25;
              const headLength = 0.32;
              const headWidth = 0.2;
              const baseX = endX - ux * headLength;
              const baseY = endY - uy * headLength;
              const leftX = baseX - uy * headWidth;
              const leftY = baseY + ux * headWidth;
              const rightX = baseX + uy * headWidth;
              const rightY = baseY - ux * headWidth;
              const color = arrowColors[arrow.color || 'green'] || arrowColors.green;
              return (
                <g key={`${arrow.from}-${arrow.to}-${index}`} opacity="0.85">
                  <line x1={from.x} y1={from.y} x2={endX} y2={endY} stroke={color} strokeWidth="0.13" strokeLinecap="round" />
                  <polygon
                    points={`${endX},${endY} ${leftX},${leftY} ${rightX},${rightY}`}
                    fill={color}
                  />
                </g>
              );
            })}
          </svg>
        )}

        {promotion && (
          <div className="promotion-overlay" onClick={(event) => event.stopPropagation()}>
            <div className="promotion-box">
              <div className="promotion-title">{t('board.promote')}</div>
              <div className="promotion-options">
                {(['q', 'r', 'b', 'n'] as BoardPiece['type'][]).map((type) => (
                  <button
                    key={type}
                    type="button"
                    className="promotion-option"
                    onClick={() => emitMove(promotion.from, promotion.to, type)}
                  >
                    <Piece type={type} color={promotion.color} />
                  </button>
                ))}
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPromotion(null)}>
                {t('common.cancel')}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function squareIsLight(square: string): boolean {
  const { file, rank } = fileRank(square);
  return (file + rank) % 2 === 1;
}

export const ALL_SQUARE_NAMES = ALL_SQUARES;
