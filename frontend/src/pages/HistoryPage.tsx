import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, ApiError, getPlayerId } from '../api';
import { useI18n } from '../i18n';
import { Modal } from '../components/Modal';
import type { GameState } from '../types';
import { bi, dateText, modeText, resultText } from '../utils';

export default function HistoryPage() {
  const { t, lang } = useI18n();
  const navigate = useNavigate();
  const [games, setGames] = useState<GameState[]>([]);
  const [mode, setMode] = useState('');
  const [result, setResult] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [importOpen, setImportOpen] = useState(false);
  const [pgn, setPgn] = useState('');
  const [importing, setImporting] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (mode) params.set('mode', mode);
      if (result) params.set('result', result);
      params.set('limit', '100');
      const data = await api.get<GameState[]>(`/api/games?${params.toString()}`);
      setGames(data);
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, result]);

  async function remove(game: GameState) {
    if (!window.confirm(t('history.confirmDelete'))) return;
    try {
      await api.del(`/api/games/${game.id}`);
      setGames((prev) => prev.filter((item) => item.id !== game.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function importPgn() {
    if (!pgn.trim()) return;
    setImporting(true);
    try {
      const imported = await api.post<GameState>('/api/import/pgn', {
        pgn,
        player_id: getPlayerId(),
      });
      setImportOpen(false);
      setPgn('');
      navigate(`/analysis/${imported.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setImporting(false);
    }
  }

  async function downloadPgn(game: GameState) {
    try {
      const text = await api.get<string>(`/api/games/${game.id}/pgn`);
      const blob = new Blob([text], { type: 'application/x-chess-pgn;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `chess-${game.id}.pgn`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('history.title')}</h1>
          <p className="muted">{t('history.subtitle')}</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setImportOpen(true)}>
          {t('history.import')}
        </button>
      </div>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="filter-row">
        <label className="inline-field">
          <span>{t('history.filterMode')}</span>
          <select className="input input-sm" value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="">{t('common.all')}</option>
            <option value="bot">{t('play.tab.bot')}</option>
            <option value="local">{t('play.tab.local')}</option>
            <option value="online">{t('play.tab.online')}</option>
            <option value="endgame">{t('nav.endgames')}</option>
            <option value="import">{t('history.import')}</option>
          </select>
        </label>
        <label className="inline-field">
          <span>{t('history.filterResult')}</span>
          <select className="input input-sm" value={result} onChange={(event) => setResult(event.target.value)}>
            <option value="">{t('common.all')}</option>
            <option value="1-0">1-0</option>
            <option value="0-1">0-1</option>
            <option value="1/2-1/2">½-½</option>
          </select>
        </label>
      </div>

      {loading ? (
        <div className="muted">{t('common.loading')}</div>
      ) : games.length === 0 ? (
        <div className="empty-state">
          <div className="empty-icon">♜</div>
          <div>{t('history.empty')}</div>
          <Link className="btn btn-primary" to="/play">
            {t('play.newGame')}
          </Link>
        </div>
      ) : (
        <div className="table-wrap card">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t('history.date')}</th>
                <th>{t('history.white')} — {t('history.black')}</th>
                <th>{t('history.mode')}</th>
                <th>{t('history.result')}</th>
                <th>{t('history.opening')}</th>
                <th>{t('history.accuracy')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {games.map((game) => (
                <tr key={game.id}>
                  <td className="nowrap" data-label={t('history.date')}>{dateText(game.created_at, lang)}</td>
                  <td data-label={`${t('history.white')} — ${t('history.black')}`}>
                    <strong>{game.white_name}</strong> — <strong>{game.black_name}</strong>
                    <div className="muted small">{game.time_control?.label || '∞'} · {game.moves_san.length} ply</div>
                  </td>
                  <td className="nowrap" data-label={t('history.mode')}>{modeText(game.mode, lang)}</td>
                  <td className="nowrap" data-label={t('history.result')}>
                    <span className={`result-pill result-${game.result === '1-0' ? 'white' : game.result === '0-1' ? 'black' : 'draw'}`}>
                      {game.result || '*'}
                    </span>
                    <div className="muted small">{game.status === 'active' ? 'active' : resultText(game.result, lang)}</div>
                  </td>
                  <td data-label={t('history.opening')}>{game.opening ? bi(game.opening.name, lang) : '—'}</td>
                  <td className="nowrap" data-label={t('history.accuracy')}>
                    {game.accuracy_white !== null || game.accuracy_black !== null
                      ? `${game.accuracy_white ?? '—'} / ${game.accuracy_black ?? '—'}`
                      : '—'}
                  </td>
                  <td className="nowrap actions-cell">
                    <button type="button" className="btn btn-sm" onClick={() => navigate(`/play?game=${game.id}`)}>
                      {t('history.replay')}
                    </button>
                    <button type="button" className="btn btn-sm" onClick={() => navigate(`/analysis/${game.id}`)}>
                      {t('history.analyze')}
                    </button>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => downloadPgn(game)}>
                      PGN
                    </button>
                    <button type="button" className="btn btn-sm btn-danger-ghost" onClick={() => remove(game)}>
                      ✕
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {importOpen && (
        <Modal title={t('history.importTitle')} onClose={() => setImportOpen(false)} wide>
          <textarea
            className="input textarea mono"
            rows={12}
            placeholder="[Event ...] 1. e4 e5 2. Nf3 Nc6 ..."
            value={pgn}
            onChange={(event) => setPgn(event.target.value)}
          />
          <div className="modal-actions">
            <button type="button" className="btn btn-ghost" onClick={() => setImportOpen(false)}>
              {t('common.cancel')}
            </button>
            <button type="button" className="btn btn-primary" onClick={importPgn} disabled={importing || !pgn.trim()}>
              {importing ? t('common.loading') : t('history.importButton')}
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
