import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, getPlayerId } from '../api';
import { useI18n } from '../i18n';
import type { EngineStatus, PuzzleSummary, StatsResponse } from '../types';
import { bi, dateText, modeText, resultText } from '../utils';

export default function HomePage() {
  const { t, lang, bi: tr } = useI18n();
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [engine, setEngine] = useState<EngineStatus | null>(null);
  const [daily, setDaily] = useState<PuzzleSummary | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([
      api.get<StatsResponse>(`/api/stats?player_id=${encodeURIComponent(getPlayerId())}`),
      api.get<EngineStatus>('/api/engine/status'),
      api.get<PuzzleSummary>('/api/puzzles/daily'),
    ])
      .then(([st, en, d]) => {
        setStats(st);
        setEngine(en);
        setDaily(d);
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, []);

  return (
    <div className="page">
      {error && <div className="alert alert-error">{error}</div>}
      <section className="hero">
        <div className="hero-text">
          <h1>{t('home.hero.title')}</h1>
          <p>{t('home.hero.subtitle')}</p>
          <div className="hero-actions">
            <Link className="btn btn-primary" to="/play">
              {t('home.playBot')}
            </Link>
            <Link className="btn" to="/analysis">
              {t('home.analyze')}
            </Link>
            <Link className="btn" to="/play?tab=online">
              {t('home.online')}
            </Link>
          </div>
          {engine && (
            <div className="engine-pill">
              <span className={`dot ${engine.kind === 'stockfish' ? 'dot-green' : 'dot-amber'}`} />
              {t('home.engine')}: {engine.name}
            </div>
          )}
        </div>
        {daily && (
          <Link to="/puzzles?daily=1" className="daily-card">
            <div className="daily-label">{t('home.dailyPuzzle')}</div>
            <div className="daily-title">{bi(daily.title, lang)}</div>
            <div className="daily-meta">
              <span>{t('puzzles.rating')} {daily.rating}</span>
              <span>{daily.themes.slice(0, 2).join(' · ')}</span>
            </div>
            <div className="daily-cta">{t('home.dailyPuzzle')} →</div>
          </Link>
        )}
      </section>

      {stats && (
        <>
          <h2 className="section-title">{t('home.stats')}</h2>
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-value">{stats.total_games}</div>
              <div className="stat-label">{t('home.games')}</div>
            </div>
            <div className="stat-card">
              <div className="stat-value">{stats.accuracy_avg !== null ? `${stats.accuracy_avg}%` : '—'}</div>
              <div className="stat-label">{t('home.accuracy')}</div>
            </div>
            <div className="stat-card">
              <div className="stat-value">{stats.puzzles.rating}</div>
              <div className="stat-label">{t('home.puzzleRating')}</div>
              <div className="stat-sub">
                {stats.puzzles.solved_total} {t('home.of')} {stats.puzzles.total} {t('home.solved')}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-value">
                {stats.lessons.completed}/{stats.lessons.total}
              </div>
              <div className="stat-label">{t('home.lessons')}</div>
            </div>
            <div className="stat-card">
              <div className="stat-value">
                {stats.openings.completed}/{stats.openings.total}
              </div>
              <div className="stat-label">{t('home.openings')}</div>
            </div>
            <div className="stat-card">
              <div className="stat-value">
                {stats.endgames.successes}/{stats.endgames.total}
              </div>
              <div className="stat-label">{t('home.endgames')}</div>
            </div>
          </div>
          <div className="home-columns">
            <section className="card">
              <div className="card-head">
                <h2>{t('home.recent')}</h2>
                <Link to="/history" className="link">
                  {t('nav.history')} →
                </Link>
              </div>
              {stats.recent_games.length === 0 ? (
                <div className="muted">{t('home.noGames')}</div>
              ) : (
                <div className="recent-list">
                  {stats.recent_games.map((game) => (
                    <div className="recent-item" key={game.id}>
                      <div className="recent-main">
                        <strong>
                          {game.white_name} — {game.black_name}
                        </strong>
                        <span className="muted">
                          {modeText(game.mode, lang)} · {game.time_control?.label || '∞'} · {dateText(game.created_at, lang)}
                        </span>
                      </div>
                      <div className="recent-side">
                        <span className="badge">{resultText(game.result, lang)}</span>
                        <Link className="btn btn-sm" to={`/analysis/${game.id}`}>
                          {t('history.analyze')}
                        </Link>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
            <section className="card quick-links">
              <h2>{t('nav.play')}</h2>
              <Link to="/play" className="quick-link">
                <span className="quick-icon">♟</span>
                <div>
                  <strong>{t('play.tab.bot')}</strong>
                  <div className="muted">{t('play.level')} 1–10</div>
                </div>
              </Link>
              <Link to="/puzzles" className="quick-link">
                <span className="quick-icon">♞</span>
                <div>
                  <strong>{t('nav.puzzles')}</strong>
                  <div className="muted">{stats.puzzles.total} {t('nav.puzzles').toLowerCase()}</div>
                </div>
              </Link>
              <Link to="/learn" className="quick-link">
                <span className="quick-icon">♜</span>
                <div>
                  <strong>{t('nav.learn')}</strong>
                  <div className="muted">{stats.lessons.total} {t('learn.lessons')}</div>
                </div>
              </Link>
              <Link to="/openings" className="quick-link">
                <span className="quick-icon">♝</span>
                <div>
                  <strong>{t('nav.openings')}</strong>
                  <div className="muted">{stats.openings.total} ECO</div>
                </div>
              </Link>
            </section>
          </div>
        </>
      )}
      {!stats && !error && <div className="muted">{t('common.loading')}</div>}
    </div>
  );
}
