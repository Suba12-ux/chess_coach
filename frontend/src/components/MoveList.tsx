import { useEffect, useRef } from 'react';
import { useI18n } from '../i18n';
import StrengthBadge from './StrengthBadge';
import type { MoveCategory } from '../types';

export interface MoveDisplayItem {
  san: string;
  uci?: string;
  category?: MoveCategory | null;
  evalText?: string | null;
  cpLoss?: number;
  accuracy?: number;
}

interface MoveListProps {
  moves: MoveDisplayItem[];
  currentIndex?: number | null;
  onSelect?: (ply: number) => void;
  emptyText?: string;
  title?: string;
  className?: string;
}

export default function MoveList({
  moves,
  currentIndex = null,
  onSelect,
  emptyText,
  title,
  className = '',
}: MoveListProps) {
  const { t } = useI18n();
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (currentIndex === null && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [moves.length, currentIndex]);

  const rows: { number: number; white?: MoveDisplayItem & { ply: number }; black?: MoveDisplayItem & { ply: number } }[] = [];
  moves.forEach((move, index) => {
    const rowNumber = Math.floor(index / 2) + 1;
    let row = rows.find((item) => item.number === rowNumber);
    if (!row) {
      row = { number: rowNumber };
      rows.push(row);
    }
    if (index % 2 === 0) row.white = { ...move, ply: index };
    else row.black = { ...move, ply: index };
  });

  function renderMove(entry?: MoveDisplayItem & { ply: number }) {
    if (!entry) return <span className="move-cell move-empty">…</span>;
    const active = currentIndex === entry.ply;
    const content = (
      <>
        <span className="move-san">{entry.san}</span>
        {entry.evalText && <span className="move-eval">{entry.evalText}</span>}
        {entry.category && (
          <StrengthBadge
            category={entry.category}
            evalText={entry.evalText}
            cpLoss={entry.cpLoss}
            accuracy={entry.accuracy}
          />
        )}
      </>
    );
    if (onSelect) {
      return (
        <button
          type="button"
          className={`move-cell move-button ${active ? 'move-active' : ''}`}
          onClick={() => onSelect(entry.ply)}
        >
          {content}
        </button>
      );
    }
    return <span className={`move-cell ${active ? 'move-active' : ''}`}>{content}</span>;
  }

  return (
    <div className={`move-list ${className}`}>
      {title && <div className="panel-subtitle">{title}</div>}
      <div className="move-list-scroll" ref={scrollRef}>
        {rows.length === 0 ? (
          <div className="muted move-list-empty">{emptyText || t('play.noMoves')}</div>
        ) : (
          rows.map((row) => (
            <div className="move-row" key={row.number}>
              <span className="move-number">{row.number}.</span>
              {renderMove(row.white)}
              {renderMove(row.black)}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
