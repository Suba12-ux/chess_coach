import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { useI18n } from '../i18n';
import Board from '../components/Board';
import type { PuzzleMoveResponse, PuzzleState, PuzzleSummary } from '../types';
import { bi as biText } from '../utils';

interface PuzzleListResponse {
  puzzles: PuzzleSummary[];
  themes: string[];
  state: PuzzleState;
}

const THEME_LABELS: Record<string, { ru: string; en: string }> = {
  mate: { ru: 'мат', en: 'mate' },
  'back-rank': { ru: 'последняя горизонталь', en: 'back rank' },
  endgame: { ru: 'эндшпиль', en: 'endgame' },
  opening: { ru: 'дебют', en: 'opening' },
  knight: { ru: 'конь', en: 'knight' },
  fork: { ru: 'вилка', en: 'fork' },
  pawn: { ru: 'пешка', en: 'pawn' },
  pin: { ru: 'связка', en: 'pin' },
  skewer: { ru: 'сквозное нападение', en: 'skewer' },
  capture: { ru: 'взятие', en: 'capture' },
  check: { ru: 'шах', en: 'check' },
  queen: { ru: 'ферзь', en: 'queen' },
  bishop: { ru: 'слон', en: 'bishop' },
  promotion: { ru: 'превращение', en: 'promotion' },
  defense: { ru: 'защита', en: 'defense' },
  deflection: { ru: 'отвлечение', en: 'deflection' },
  support: { ru: 'поддержка', en: 'support' },
};

export default function PuzzlesPage() {
  const { t, bi, lang } = useI18n();
  const [searchParams, setSearchParams] = useSearchParams();
  const [puzzles, setPuzzles] = useState<PuzzleSummary[]>([]);
  const [themes, setThemes] = useState<string[]>([]);
  const [puzzleState, setPuzzleState] = useState<PuzzleState | null>(null);
  const [current, setCurrent] = useState<PuzzleSummary | null>(null);
  const [boardFen, setBoardFen] = useState('');
  const [ply, setPly] = useState(0);
  const [solved, setSolved] = useState(false);
  const [feedback, setFeedback] = useState<{ correct: boolean; text: string } | null>(null);
  const [hintText, setHintText] = useState('');
  const [hintSquares, setHintSquares] = useState<string[]>([]);
  const [solutionMoves, setSolutionMoves] = useState<string[] | null>(null);
  const [lastMove, setLastMove] = useState<{ from: string; to: string } | null>(null);
  const [orientation, setOrientation] = useState<'white' | 'black'>('white');
  const [boardKey, setBoardKey] = useState(0);
  const [theme, setTheme] = useState('');
  const [difficulty, setDifficulty] = useState('');
  const [unsolvedOnly, setUnsolvedOnly] = useState(false);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const startedAtRef = useRef<number>(Date.now());
  const initialDailyRef = useRef(searchParams.get('daily') === '1');
  const firstFilterRef = useRef(true);

  async function loadList(selectedId?: string | null) {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (theme) params.set('theme', theme);
      if (difficulty) params.set('difficulty', difficulty);
      if (unsolvedOnly) params.set('unsolved_only', 'true');
      const data = await api.get<PuzzleListResponse>(`/api/puzzles?${params.toString()}`);
      setPuzzles(data.puzzles);
      setThemes(data.themes);
      setPuzzleState(data.state);
      const targetId = selectedId ?? current?.id;
      const present = data.puzzles.find((item) => item.id === targetId);
      if (present) {
        await selectPuzzle(present.id, false);
      } else if (data.puzzles.length > 0) {
        await selectPuzzle(data.puzzles[0].id, false);
      } else {
        setCurrent(null);
        setBoardFen('');
      }
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function selectPuzzle(id: string, updateUrl = true) {
    try {
      const data = await api.get<PuzzleSummary>(`/api/puzzles/${id}`);
      setCurrent(data);
      resetBoard(data);
      if (data.state) setPuzzleState(data.state);
      if (updateUrl && initialDailyRef.current) {
        initialDailyRef.current = false;
        setSearchParams({});
      }
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  function resetBoard(puzzle: PuzzleSummary) {
    setBoardFen(puzzle.fen);
    setPly(0);
    setSolved(false);
    setFeedback(null);
    setHintText('');
    setHintSquares([]);
    setSolutionMoves(null);
    setLastMove(null);
    setBoardKey((key) => key + 1);
    startedAtRef.current = Date.now();
  }

  useEffect(() => {
    async function boot() {
      setLoading(true);
      try {
        if (initialDailyRef.current) {
          const daily = await api.get<PuzzleSummary>('/api/puzzles/daily');
          const list = await api.get<PuzzleListResponse>('/api/puzzles');
          setPuzzles(list.puzzles);
          setThemes(list.themes);
          setPuzzleState(daily.state || list.state);
          setCurrent(daily);
          resetBoard(daily);
          initialDailyRef.current = false;
        } else {
          await loadList();
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
      }
    }
    boot();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (firstFilterRef.current) {
      firstFilterRef.current = false;
      return;
    }
    loadList();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme, difficulty, unsolvedOnly]);

  const filteredPuzzles = useMemo(() => {
    if (!search.trim()) return puzzles;
    const q = search.toLowerCase();
    return puzzles.filter(
      (p) =>
        bi(p.title).toLowerCase().includes(q) ||
        p.id.toLowerCase().includes(q) ||
        p.themes.some((th) => th.includes(q)),
    );
  }, [puzzles, search, lang]);

  async function handleMove(move: { from: string; to: string; promotion?: string }) {
    if (!current || solved) return;
    const uci = `${move.from}${move.to}${move.promotion || ''}`;
    try {
      const res = await api.post<PuzzleMoveResponse>(`/api/puzzles/${current.id}/move`, {
        ply,
        uci,
        elapsed_ms: Math.max(0, Date.now() - startedAtRef.current),
      });
      setPuzzleState(res.state);
      setCurrent((prev) => (prev ? { ...prev, progress: res.progress } : prev));
      setPuzzles((prev) => prev.map((p) => (p.id === current.id ? { ...p, progress: res.progress } : p)));
      if (!res.correct) {
        setFeedback({ correct: false, text: bi(res.message) });
        setHintSquares([]);
        setBoardKey((key) => key + 1);
        return;
      }
      setHintSquares([]);
      setLastMove({ from: move.from, to: move.to });
      setBoardFen(res.fen);
      let text = bi(res.message);
      if (res.opponent_move) {
        text += ` · ${t('puzzles.opponentReply')}: ${res.opponent_move.san}`;
        setLastMove({ from: res.opponent_move.from, to: res.opponent_move.to });
      }
      setFeedback({ correct: true, text });
      if (res.solved) {
        setSolved(true);
        setPly(0);
      } else if (res.next_ply !== null) {
        setPly(res.next_ply);
      }
    } catch (err) {
      setFeedback({ correct: false, text: err instanceof ApiError ? err.message : String(err) });
      setBoardKey((key) => key + 1);
    }
  }

  async function hint() {
    if (!current || solved) return;
    try {
      const res = await api.get<{ hint: { ru: string; en: string }; from: string; to: string }>(
        `/api/puzzles/${current.id}/hint?ply=${ply}`,
      );
      setHintText(bi(res.hint));
      setHintSquares([res.from, res.to]);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function reveal() {
    if (!current) return;
    try {
      const res = await api.get<{ solution: string[] }>(`/api/puzzles/${current.id}/solution`);
      setSolutionMoves(res.solution);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  function nextPuzzle() {
    if (filteredPuzzles.length === 0) return;
    const index = filteredPuzzles.findIndex((p) => p.id === current?.id);
    const next = filteredPuzzles[(index + 1 + filteredPuzzles.length) % filteredPuzzles.length];
    selectPuzzle(next.id);
  }

  function themeLabel(themeId: string): string {
    return bi(THEME_LABELS[themeId] || { ru: themeId, en: themeId });
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('puzzles.title')}</h1>
          <p className="muted">{t('puzzles.subtitle')}</p>
        </div>
        {puzzleState && (
          <div className="puzzle-stats-strip">
            <div>
              <span className="muted small">{t('puzzles.yourRating')}</span>
              <strong>{puzzleState.rating}</strong>
            </div>
            <div>
              <span className="muted small">{t('puzzles.streak')}</span>
              <strong>{puzzleState.streak} / {puzzleState.best_streak}</strong>
            </div>
            <div>
              <span className="muted small">{t('puzzles.solved')}</span>
              <strong>{puzzleState.solved_total} / {puzzleState.total}</strong>
            </div>
          </div>
        )}
      </div>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="puzzle-layout">
        <div className="puzzle-board-col">
          {current ? (
            <>
              <div className="card board-card">
                <Board
                  key={`${current.id}-${boardKey}`}
                  fen={boardFen}
                  orientation={orientation}
                  lastMove={lastMove}
                  interactive={!solved && !solutionMoves}
                  legalMoves={null}
                  onMove={handleMove}
                  hintSquares={hintSquares}
                  showCoordinates={true}
                  legalHighlight={true}
                  autoPromote={false}
                />
              </div>
              <div className="card puzzle-controls">
                <button type="button" className="btn" onClick={hint} disabled={solved || Boolean(solutionMoves)}>
                  {t('puzzles.hint')}
                </button>
                <button type="button" className="btn" onClick={reveal} disabled={solved || Boolean(solutionMoves)}>
                  {t('puzzles.showSolution')}
                </button>
                <button type="button" className="btn" onClick={() => resetBoard(current)}>
                  {t('puzzles.retry')}
                </button>
                <button type="button" className="btn btn-primary" onClick={nextPuzzle}>
                  {t('puzzles.next')} →
                </button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOrientation((o) => (o === 'white' ? 'black' : 'white'))}>
                  {t('common.flip')}
                </button>
              </div>
            </>
          ) : (
            <div className="card muted">{loading ? t('common.loading') : t('puzzles.select')}</div>
          )}
        </div>

        <div className="puzzle-info-col">
          {current && (
            <div className="card">
              <div className="puzzle-title-row">
                <div>
                  <h2>{bi(current.title)}</h2>
                  <div className="muted">{bi(current.description)}</div>
                </div>
                <div className="puzzle-rating-box">
                  <span className="muted small">{t('puzzles.rating')}</span>
                  <strong>{current.rating}</strong>
                </div>
              </div>
              <div className="chips-row">
                {current.themes.map((th) => (
                  <span className="chip" key={th}>{themeLabel(th)}</span>
                ))}
                <span className="chip">★ {current.difficulty}/5</span>
                {current.daily_date && <span className="chip chip-accent">{t('puzzles.daily')}</span>}
                {current.progress?.solved && <span className="chip chip-success">✓ {t('puzzles.solved')}</span>}
              </div>
              {feedback && (
                <div className={`alert ${feedback.correct ? 'alert-success' : 'alert-warning'}`}>
                  {feedback.text}
                </div>
              )}
              {solved && !feedback && <div className="alert alert-success">{t('puzzles.solvedBanner')}</div>}
              {hintText && (
                <div className="alert alert-info">
                  <strong>{t('puzzles.hintShown')}:</strong> {hintText}
                </div>
              )}
              {solutionMoves && (
                <div className="alert alert-info">
                  <strong>{t('puzzles.solution')}:</strong> {solutionMoves.join(' ')}
                  <div>
                    <button type="button" className="btn btn-sm" onClick={() => resetBoard(current)}>
                      {t('puzzles.retry')}
                    </button>
                  </div>
                </div>
              )}
              <div className="muted small">
                {t('puzzles.attempts')}: {current.progress?.attempts ?? 0}
                {current.progress?.best_ms != null && ` · ${(current.progress.best_ms / 1000).toFixed(1)}s`}
              </div>
            </div>
          )}

          <div className="card">
            <div className="card-head">
              <h3>{t('puzzles.list')}</h3>
              <span className="muted small">{filteredPuzzles.length}</span>
            </div>
            <div className="puzzle-filters">
              <input
                className="input input-sm"
                placeholder={t('puzzles.search')}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
              <div className="filter-row filter-row-compact">
                <select className="input input-sm" value={theme} onChange={(event) => setTheme(event.target.value)}>
                  <option value="">{t('puzzles.filterTheme')}</option>
                  {themes.map((th) => (
                    <option key={th} value={th}>{themeLabel(th)}</option>
                  ))}
                </select>
                <select className="input input-sm" value={difficulty} onChange={(event) => setDifficulty(event.target.value)}>
                  <option value="">{t('puzzles.difficulty')}</option>
                  {[1, 2, 3, 4, 5].map((d) => (
                    <option key={d} value={d}>{'★'.repeat(d)}</option>
                  ))}
                </select>
              </div>
              <label className="checkbox-row checkbox-sm">
                <input type="checkbox" checked={unsolvedOnly} onChange={(event) => setUnsolvedOnly(event.target.checked)} />
                <span>{t('puzzles.unsolvedOnly')}</span>
              </label>
            </div>
            <div className="puzzle-list">
              {filteredPuzzles.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className={`puzzle-list-item ${current?.id === p.id ? 'puzzle-list-item-active' : ''}`}
                  onClick={() => selectPuzzle(p.id)}
                >
                  <div className="puzzle-list-main">
                    <strong>{bi(p.title)}</strong>
                    <span className="muted small">{p.rating} · {p.themes.slice(0, 2).map(themeLabel).join(', ')}</span>
                  </div>
                  {p.progress?.solved && <span className="solved-mark">✓</span>}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
      {loading && !current && <div className="muted">{t('common.loading')}</div>}
      {biText(null, lang) && <span />}
    </div>
  );
}
