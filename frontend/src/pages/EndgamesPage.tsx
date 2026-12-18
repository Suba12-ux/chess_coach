import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, getPlayerId } from '../api';
import { useI18n } from '../i18n';
import type { EndgameDrill, GameState } from '../types';
import { goalText } from '../utils';

export default function EndgamesPage() {
  const { t, bi } = useI18n();
  const navigate = useNavigate();
  const [drills, setDrills] = useState<EndgameDrill[]>([]);
  const [error, setError] = useState('');
  const [startingId, setStartingId] = useState<string | null>(null);

  useEffect(() => {
    api
      .get<{ endgames: EndgameDrill[] }>('/api/endgames')
      .then((data) => setDrills(data.endgames))
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, []);

  async function start(drill: EndgameDrill) {
    setStartingId(drill.id);
    try {
      const name = localStorage.getItem('chess_trainer_nickname') || 'Player';
      const game = await api.post<GameState>(`/api/endgames/${drill.id}/start`, {
        player_name: name,
        player_id: getPlayerId(),
      });
      navigate(`/play?game=${game.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setStartingId(null);
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('endgames.title')}</h1>
          <p className="muted">{t('endgames.subtitle')}</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="cards-grid">
        {drills.map((drill) => (
          <article className="card drill-card" key={drill.id}>
            <div className="drill-head">
              <h3>{bi(drill.title)}</h3>
              <span className="badge">{goalText(drill.goal, 'ru')}</span>
            </div>
            <p className="muted">{bi(drill.description)}</p>
            <div className="drill-meta">
              <span>
                {t('endgames.goal')}: {goalText(drill.goal, 'ru')}
              </span>
              <span>
                {t('endgames.movesLimit')}: {drill.max_moves}
              </span>
            </div>
            <div className="drill-hint">
              <strong>{t('endgames.hint')}:</strong> {bi(drill.hint)}
            </div>
            <div className="drill-footer">
              <div className="muted small">
                {t('endgames.successes')}: {drill.stats.successes} · {t('endgames.attempts')}: {drill.stats.attempts}
              </div>
              <button type="button" className="btn btn-primary" onClick={() => start(drill)} disabled={startingId === drill.id}>
                {startingId === drill.id ? t('common.loading') : t('endgames.start')}
              </button>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
