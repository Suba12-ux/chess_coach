import { useLiveRemaining } from '../hooks';
import { formatClock } from '../utils';

export default function Clock({
  ms,
  active,
  syncedAt,
  timed,
  label,
}: {
  ms: number | null;
  active: boolean;
  syncedAt: number;
  timed: boolean;
  label?: string;
}) {
  const remaining = timed ? useLiveRemaining(ms, active, syncedAt) : null;
  const value = timed ? remaining : null;
  const low = timed && value !== null && value < 20000;
  const critical = timed && value !== null && value < 5000;
  return (
    <div className={`clock ${active ? 'clock-active' : ''} ${low ? 'clock-low' : ''} ${critical ? 'clock-critical' : ''}`}>
      {label && <span className="clock-label">{label}</span>}
      <span className="clock-value">{timed ? formatClock(value) : '∞'}</span>
    </div>
  );
}
