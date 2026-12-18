import type { BoardPiece } from '../utils';

const SOLID_GLYPHS: Record<BoardPiece['type'], string> = {
  k: '♚',
  q: '♛',
  r: '♜',
  b: '♝',
  n: '♞',
  p: '♟',
};

export function Piece({ type, color, className = '' }: BoardPiece & { className?: string }) {
  const isWhite = color === 'w';
  return (
    <svg
      viewBox="0 0 100 100"
      className={`piece-svg ${isWhite ? 'piece-white' : 'piece-black'} ${className}`}
      aria-hidden="true"
    >
      <text
        x="50"
        y="80"
        textAnchor="middle"
        fontSize="86"
        fontFamily="'Segoe UI Symbol', 'Noto Sans Symbols 2', 'DejaVu Sans', sans-serif"
        fill={isWhite ? '#f7f2e8' : '#2a231d'}
        stroke={isWhite ? '#3b2d22' : '#070605'}
        strokeWidth="3"
        paintOrder="stroke"
        style={{ filter: 'drop-shadow(0 2px 2px rgba(0,0,0,0.35))' }}
      >
        {SOLID_GLYPHS[type]}
      </text>
    </svg>
  );
}

export function PieceBySymbol({ symbol }: { symbol: string }) {
  const color = symbol === symbol.toUpperCase() ? 'w' : 'b';
  const type = symbol.toLowerCase() as BoardPiece['type'];
  return <Piece type={type} color={color} />;
}
