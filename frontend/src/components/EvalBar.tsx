import type { EvalInfo, Side } from '../types';

export default function EvalBar({
  evalInfo,
  orientation = 'white',
}: {
  evalInfo?: EvalInfo | null;
  orientation?: Side;
}) {
  const whitePct = evalInfo ? Math.max(0, Math.min(100, evalInfo.white_win_pct)) : 50;
  const blackPct = 100 - whitePct;
  const topIsWhite = orientation === 'black';
  const topPct = topIsWhite ? whitePct : blackPct;
  const bottomPct = 100 - topPct;
  const text = evalInfo ? evalInfo.text : '—';
  return (
    <div className="eval-bar-wrap" title={evalInfo?.text || ''}>
      <div className="eval-bar-text">{text}</div>
      <div className="eval-bar">
        <div className={`eval-bar-part ${topIsWhite ? 'eval-white' : 'eval-black'}`} style={{ height: `${topPct}%` }} />
        <div className={`eval-bar-part ${topIsWhite ? 'eval-black' : 'eval-white'}`} style={{ height: `${bottomPct}%` }} />
      </div>
    </div>
  );
}
