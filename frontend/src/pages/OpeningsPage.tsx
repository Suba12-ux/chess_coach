import { useEffect, useMemo, useState } from 'react';
import { Chess } from 'chess.js';
import { api, ApiError } from '../api';
import { useI18n } from '../i18n';
import Board from '../components/Board';
import type { Opening, Settings } from '../types';
import { fenAtPly, uciToMove } from '../utils';

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

function sanToUci(movesSan: string[]): string[] {
  const chess = new Chess();
  const result: string[] = [];
  for (const san of movesSan) {
    try {
      const move = chess.move(san);
      result.push(`${move.from}${move.to}${move.promotion || ''}`);
    } catch {
      break;
    }
  }
  return result;
}

interface OpeningCheckResponse {
  correct: boolean;
  expected_uci: string;
  expected_san: string;
  next_ply: number;
  line_length: number;
  progress: { completed: boolean; best_score: number };
}

export default function OpeningsPage() {
  const { t, bi, lang } = useI18n();
  const [openings, setOpenings] = useState<Opening[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [previewPly, setPreviewPly] = useState(0);
  const [trainerActive, setTrainerActive] = useState(false);
  const [trainerPly, setTrainerPly] = useState(0);
  const [trainerDone, setTrainerDone] = useState(false);
  const [feedback, setFeedback] = useState<{ correct: boolean; text: string } | null>(null);
  const [boardKey, setBoardKey] = useState(0);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([
      api.get<{ openings: Opening[] }>('/api/openings'),
      api.get<Settings>('/api/settings').catch(() => null),
    ])
      .then(([data, st]) => {
        setOpenings(data.openings);
        setSettings(st);
        if (data.openings.length > 0) setSelectedId(data.openings[0].id);
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, []);

  const selected = openings.find((item) => item.id === selectedId) || null;
  const uciMoves = useMemo(() => (selected ? sanToUci(selected.moves) : []), [selected]);

  function selectOpening(opening: Opening) {
    setSelectedId(opening.id);
    setPreviewPly(0);
    setTrainerActive(false);
    setTrainerPly(0);
    setTrainerDone(false);
    setFeedback(null);
  }

  function startTrainer() {
    setTrainerActive(true);
    setTrainerPly(0);
    setTrainerDone(false);
    setFeedback(null);
    setBoardKey((key) => key + 1);
  }

  function stopTrainer() {
    setTrainerActive(false);
    setTrainerPly(0);
    setTrainerDone(false);
    setFeedback(null);
    setPreviewPly(0);
  }

  async function handleTrainerMove(move: { from: string; to: string; promotion?: string }) {
    if (!selected || trainerDone) return;
    const uci = `${move.from}${move.to}${move.promotion || ''}`;
    try {
      const res = await api.post<OpeningCheckResponse>(`/api/openings/${selected.id}/check`, {
        ply: trainerPly,
        uci,
      });
      if (!res.correct) {
        setFeedback({ correct: false, text: `${t('openings.wrong')} ${res.expected_san}` });
        setBoardKey((key) => key + 1);
        return;
      }
      let finalProgress = res.progress;
      let nextPly = trainerPly + 1;
      setFeedback({ correct: true, text: t('openings.correct') });
      while (nextPly < uciMoves.length) {
        // The engine/opponent answers the opening line automatically after the player's move.
        const opponent = await api.post<OpeningCheckResponse>(`/api/openings/${selected.id}/check`, {
          ply: nextPly,
          uci: uciMoves[nextPly],
        });
        finalProgress = opponent.progress;
        nextPly += 1;
        if (nextPly % 2 === 0) break;
      }
      setOpenings((prev) =>
        prev.map((item) => (item.id === selected.id ? { ...item, progress: finalProgress } : item)),
      );
      setTrainerPly(nextPly);
      if (nextPly >= uciMoves.length) {
        setTrainerDone(true);
      }
    } catch (err) {
      setFeedback({ correct: false, text: err instanceof ApiError ? err.message : String(err) });
      setBoardKey((key) => key + 1);
    }
  }

  const filtered = openings.filter((opening) => {
    if (!search.trim()) return true;
    const query = search.toLowerCase();
    return (
      opening.name.ru.toLowerCase().includes(query) ||
      opening.name.en.toLowerCase().includes(query) ||
      opening.eco.toLowerCase().includes(query)
    );
  });

  const activePly = trainerActive ? trainerPly : previewPly;
  const boardFen = fenAtPly(START_FEN, uciMoves, activePly);
  const lastUci = activePly > 0 ? uciMoves[activePly - 1] : null;
  const lastMove = lastUci ? uciToMove(lastUci) : null;

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('openings.title')}</h1>
          <p className="muted">{t('openings.subtitle')}</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="openings-layout">
        <aside className="openings-sidebar card">
          <input
            className="input input-sm"
            placeholder={t('openings.search')}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <div className="openings-list">
            {filtered.map((opening) => (
              <button
                key={opening.id}
                type="button"
                className={`opening-item ${selectedId === opening.id ? 'opening-item-active' : ''}`}
                onClick={() => selectOpening(opening)}
              >
                <div className="opening-item-main">
                  <strong>{bi(opening.name)}</strong>
                  <span className="muted small">{opening.eco} · {opening.moves.length} ply</span>
                </div>
                {opening.progress.completed && <span className="badge badge-success">✓</span>}
              </button>
            ))}
          </div>
        </aside>

        <div className="openings-main">
          {!selected ? (
            <div className="card muted">{t('openings.select')}</div>
          ) : (
            <>
              <div className="openings-board-col">
                <div className="card board-card">
                  <Board
                    key={`${selected.id}-${activePly}-${boardKey}`}
                    fen={boardFen}
                    orientation="white"
                    lastMove={lastMove}
                    interactive={trainerActive && !trainerDone}
                    legalMoves={null}
                    onMove={handleTrainerMove}
                    hintSquares={[]}
                    showCoordinates={settings?.coordinates ?? true}
                    legalHighlight={settings?.legal_moves ?? true}
                    autoPromote={settings?.auto_promote ?? false}
                  />
                </div>
                {!trainerActive ? (
                  <div className="card playback-controls">
                    <div className="playback-row">
                      <button type="button" className="btn btn-sm" onClick={() => setPreviewPly(0)} disabled={previewPly === 0}>⏮</button>
                      <button type="button" className="btn btn-sm" onClick={() => setPreviewPly((p) => Math.max(0, p - 1))} disabled={previewPly === 0}>←</button>
                      <span className="playback-counter">{previewPly} / {uciMoves.length}</span>
                      <button type="button" className="btn btn-sm" onClick={() => setPreviewPly((p) => Math.min(uciMoves.length, p + 1))} disabled={previewPly >= uciMoves.length}>→</button>
                      <button type="button" className="btn btn-sm" onClick={() => setPreviewPly(uciMoves.length)} disabled={previewPly >= uciMoves.length}>⏭</button>
                    </div>
                    <button type="button" className="btn btn-primary" onClick={startTrainer}>{t('openings.startTrainer')}</button>
                  </div>
                ) : (
                  <div className="card playback-controls">
                    <div className="trainer-status">
                      {trainerDone ? (
                        <span className="badge badge-success">✓ {t('openings.completed')}</span>
                      ) : (
                        <span className="badge">{t('openings.yourMove')} ({trainerPly + 1}/{uciMoves.length})</span>
                      )}
                    </div>
                    {feedback && (
                      <div className={`alert ${feedback.correct ? 'alert-success' : 'alert-warning'}`}>{feedback.text}</div>
                    )}
                    <div className="playback-row">
                      <button type="button" className="btn btn-sm" onClick={startTrainer}>{t('openings.retry')}</button>
                      <button type="button" className="btn btn-sm btn-ghost" onClick={stopTrainer}>{t('openings.playback')}</button>
                    </div>
                  </div>
                )}
              </div>

              <div className="openings-info-col">
                <div className="card">
                  <div className="opening-title-row">
                    <div>
                      <h2>{bi(selected.name)}</h2>
                      <div className="muted">{selected.eco}</div>
                    </div>
                    {selected.progress.completed && <span className="badge badge-success">✓ {t('openings.completed')}</span>}
                  </div>
                  <p>{bi(selected.description)}</p>
                  <div className="panel-subtitle">{t('openings.line')}</div>
                  <div className="line-moves">
                    {selected.moves.map((san, index) => (
                      <button
                        key={`${san}-${index}`}
                        type="button"
                        className={`line-move ${previewPly === index + 1 && !trainerActive ? 'line-move-active' : ''} ${trainerPly > index && trainerActive ? 'line-move-done' : ''}`}
                        onClick={() => {
                          if (!trainerActive) setPreviewPly(index + 1);
                        }}
                      >
                        {index % 2 === 0 && <span className="move-number">{Math.floor(index / 2) + 1}.</span>}
                        {san}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="card">
                  <h3>{t('openings.ideas')}</h3>
                  <ul className="ideas-list">
                    {(selected.ideas[lang] || selected.ideas.ru || []).map((idea, index) => (
                      <li key={index}>{idea}</li>
                    ))}
                  </ul>
                </div>
                <div className="card">
                  <h3>{t('openings.traps')}</h3>
                  <p>{bi(selected.traps)}</p>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
