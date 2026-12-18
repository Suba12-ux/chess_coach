import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Chess } from 'chess.js';
import { api, ApiError, getPlayerId } from '../api';
import { useI18n } from '../i18n';
import Board, { type BoardArrow } from '../components/Board';
import CoachPanel from '../components/CoachPanel';
import EvalBar from '../components/EvalBar';
import MoveList, { type MoveDisplayItem } from '../components/MoveList';
import StrengthBadge from '../components/StrengthBadge';
import { Modal } from '../components/Modal';
import { commentarySpeechText, fetchMoveCommentary } from '../coach';
import { useTts } from '../hooks';
import type {
  EngineEvalResponse,
  GameState,
  MoveCommentary,
  ReviewJob,
  ReviewResult,
  Settings,
} from '../types';
import { CLASSIFICATIONS_FOR_UI } from './analysisConstants';
import { fenAtPly, uciToMove, formatSeconds } from '../utils';

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

const REVIEW_PROFILES: Record<string, { labelKey: string; depth: number; movetime_ms: number }> = {
  fast: { labelKey: 'analysis.profile.fast', depth: 8, movetime_ms: 100 },
  standard: { labelKey: 'analysis.profile.standard', depth: 10, movetime_ms: 220 },
  deep: { labelKey: 'analysis.profile.deep', depth: 14, movetime_ms: 450 },
};

export default function AnalysisPage() {
  const { gameId } = useParams();
  const navigate = useNavigate();
  const { t, bi: tr, lang } = useI18n();

  const [settings, setSettings] = useState<Settings | null>(null);
  const [game, setGame] = useState<GameState | null>(null);
  const [startFen, setStartFen] = useState(START_FEN);
  const [movesUci, setMovesUci] = useState<string[]>([]);
  const [movesSan, setMovesSan] = useState<string[]>([]);
  const [currentPly, setCurrentPly] = useState(0);
  const [orientation, setOrientation] = useState<'white' | 'black'>('white');
  const [exploreMoves, setExploreMoves] = useState<string[]>([]);
  const [exploreSan, setExploreSan] = useState<string[]>([]);
  const [evalData, setEvalData] = useState<EngineEvalResponse | null>(null);
  const [evalLoading, setEvalLoading] = useState(false);
  const [review, setReview] = useState<ReviewResult | null>(null);
  const [reviewJob, setReviewJob] = useState<ReviewJob | null>(null);
  const [profile, setProfile] = useState('standard');
  const [importOpen, setImportOpen] = useState(false);
  const [importTab, setImportTab] = useState<'pgn' | 'fen'>('pgn');
  const [pgnInput, setPgnInput] = useState('');
  const [fenInput, setFenInput] = useState('');
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [loading, setLoading] = useState(Boolean(gameId));
  const [commentMap, setCommentMap] = useState<Record<number, MoveCommentary>>({});
  const [commentLoadingIndex, setCommentLoadingIndex] = useState<number | null>(null);
  const [commentError, setCommentError] = useState('');
  const commentRef = useRef<Record<number, MoveCommentary>>({});

  const commentaryEnabled = settings?.commentary_enabled ?? true;
  const voiceEnabled = settings?.commentary_voice ?? true;
  const showArrow = settings?.show_best_move_arrow ?? true;
  const { speakingKey, voiceError, speakNow: speakCommentNow, stop: stopSpeech } = useTts(lang);

  function updateShowArrow(next: boolean) {
    setSettings((prev) => (prev ? { ...prev, show_best_move_arrow: next } : prev));
    api.put('/api/settings', { show_best_move_arrow: next }).catch(() => undefined);
  }

  useEffect(() => {
    api
      .get<Settings>('/api/settings')
      .then((st) => setSettings(st))
      .catch(() => undefined);
  }, []);

  function loadStateFromGame(loaded: GameState) {
    setGame(loaded);
    setStartFen(loaded.start_fen);
    setMovesUci(loaded.moves_uci || []);
    setMovesSan(loaded.moves_san || []);
    setCurrentPly(0);
    setExploreMoves([]);
    setExploreSan([]);
    setReview(loaded.review || null);
    setReviewJob(null);
    setEvalData(null);
    setOrientation(loaded.local_side || 'white');
    setError('');
  }

  useEffect(() => {
    if (!gameId) {
      setGame(null);
      setStartFen(START_FEN);
      setMovesUci([]);
      setMovesSan([]);
      setCurrentPly(0);
      setReview(null);
      setReviewJob(null);
      setExploreMoves([]);
      setExploreSan([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    api
      .get<GameState>(`/api/games/${gameId}`)
      .then((loaded) => loadStateFromGame(loaded))
      .catch((err) => setError(err instanceof ApiError ? err.message : String(err)))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gameId]);

  const baseFen = useMemo(() => fenAtPly(startFen, movesUci, currentPly), [startFen, movesUci, currentPly]);
  const currentFen = useMemo(
    () => (exploreMoves.length > 0 ? fenAtPly(baseFen, exploreMoves, exploreMoves.length) : baseFen),
    [baseFen, exploreMoves],
  );

  const currentLastMove = useMemo(() => {
    if (exploreMoves.length > 0) {
      const uci = exploreMoves[exploreMoves.length - 1];
      return uciToMove(uci);
    }
    if (currentPly > 0 && movesUci.length >= currentPly) {
      return uciToMove(movesUci[currentPly - 1]);
    }
    return null;
  }, [exploreMoves, currentPly, movesUci]);

  const reviewEvalAtPly = useMemo(() => {
    if (!review || exploreMoves.length > 0) return null;
    return review.eval_graph.find((point) => point.index === currentPly)?.eval || null;
  }, [review, currentPly, exploreMoves.length]);

  useEffect(() => {
    commentRef.current = {};
    setCommentMap({});
    setCommentLoadingIndex(null);
    setCommentError('');
    stopSpeech();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [review]);

  const coachPly = review && currentPly > 0 && exploreMoves.length === 0 ? currentPly - 1 : null;

  useEffect(() => {
    if (!review || coachPly === null || !commentaryEnabled) return;
    const move = review.moves[coachPly];
    if (!move) return;
    if (commentRef.current[coachPly]) {
      setCommentError('');
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setCommentLoadingIndex(coachPly);
      setCommentError('');
      try {
        const comment = await fetchMoveCommentary({
          fen_before: move.fen_before,
          uci: move.uci,
          ply: coachPly,
          move_number: move.move_number,
          side: move.side,
          language: lang,
          opening_name: review.opening
            ? tr(review.opening.name)
            : game?.opening
              ? tr(game.opening.name)
              : null,
          quality: {
            classification: move.classification,
            cp_loss: move.cp_loss,
            accuracy: move.accuracy,
            eval_before: move.eval_before,
            eval_after: move.eval_after,
            best_move_san: move.best_move_san,
            best_line_pv_san: move.best_line?.pv_san?.slice(0, 8) || [],
          },
        });
        if (cancelled) return;
        commentRef.current = { ...commentRef.current, [coachPly]: comment };
        setCommentMap({ ...commentRef.current });
        if (voiceEnabled) void speakCommentNow(String(coachPly), commentarySpeechText(comment));
      } catch {
        if (!cancelled) setCommentError(t('coach.error'));
      } finally {
        if (!cancelled) setCommentLoadingIndex((current) => (current === coachPly ? null : current));
      }
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [review, coachPly, commentaryEnabled, voiceEnabled, lang]);

  // Engine evaluation for the currently displayed position.
  useEffect(() => {
    if (!currentFen) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setEvalLoading(true);
      api
        .post<EngineEvalResponse>(
          '/api/engine/eval',
          {
            fen: currentFen,
            movetime_ms: Math.min(1000, Math.max(150, settings?.engine_movetime_ms || 300)),
            multipv: 3,
          },
          controller.signal,
        )
        .then((data) => {
          if (controller.signal.aborted) return;
          setEvalData(data);
          setEvalLoading(false);
          setError((prev) => (prev && prev.includes('движок') ? '' : prev));
        })
        .catch((err) => {
          if (controller.signal.aborted) return;
          setEvalLoading(false);
          if (err instanceof ApiError && err.name !== 'AbortError') {
            setError(err.message);
          }
        });
    }, 220);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [currentFen, settings?.engine_movetime_ms]);

  // Poll review job progress.
  useEffect(() => {
    if (!reviewJob?.id || reviewJob.status === 'done' || reviewJob.status === 'error') return;
    let stopped = false;
    const timer = window.setInterval(async () => {
      try {
        const job = await api.get<ReviewJob>(`/api/analysis/jobs/${reviewJob.id}`);
        if (stopped) return;
        setReviewJob(job);
        if (job.status === 'done') {
          if (job.result) setReview(job.result);
          setError('');
          window.clearInterval(timer);
        } else if (job.status === 'error') {
          setError(job.error || 'Review failed');
          window.clearInterval(timer);
        }
      } catch (err) {
        if (!stopped) {
          setError(err instanceof Error ? err.message : String(err));
          window.clearInterval(timer);
        }
      }
    }, 350);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reviewJob?.id]);

  function goToPly(ply: number) {
    const clamped = Math.max(0, Math.min(movesUci.length, ply));
    setCurrentPly(clamped);
    setExploreMoves([]);
    setExploreSan([]);
  }

  useEffect(() => {
    function handler(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;
      if (importOpen) return;
      if (event.key === 'ArrowLeft') {
        event.preventDefault();
        goToPly(currentPly - 1);
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        goToPly(currentPly + 1);
      } else if (event.key === 'Home') {
        event.preventDefault();
        goToPly(0);
      } else if (event.key === 'End') {
        event.preventDefault();
        goToPly(movesUci.length);
      }
    }
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentPly, movesUci.length, importOpen]);

  function handleBoardMove(move: { from: string; to: string; promotion?: string }) {
    let san = `${move.from}${move.to}`;
    try {
      const chess = new Chess(currentFen);
      const played = chess.move({ from: move.from, to: move.to, promotion: move.promotion || 'q' });
      if (played) san = played.san;
    } catch {
      // ignore SAN extraction errors
    }
    const uci = `${move.from}${move.to}${move.promotion || ''}`;
    setExploreMoves((prev) => [...prev, uci]);
    setExploreSan((prev) => [...prev, san]);
  }

  function returnToGame() {
    setExploreMoves([]);
    setExploreSan([]);
  }

  function showToast(message: string) {
    setToast(message);
    window.setTimeout(() => setToast(''), 2500);
  }

  async function copyText(text: string, message: string) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // ignore clipboard failures
    }
    showToast(message);
  }

  function buildPgnText(): string {
    if (game?.pgn) return game.pgn;
    if (!movesSan.length) return '';
    let result = '*';
    const lines: string[] = [];
    for (let i = 0; i < movesSan.length; i += 2) {
      const num = i / 2 + 1;
      lines.push(`${num}. ${movesSan[i]}${movesSan[i + 1] ? ` ${movesSan[i + 1]}` : ''}`);
    }
    return `[Event "Chess Trainer"]\n[Site "local"]\n[Result "${result}"]\n\n${lines.join(' ')}`;
  }

  async function startReview() {
    if (!movesUci.length && !gameId) {
      showToast(tr({ ru: 'Загрузите партию или сделайте ходы для обзора', en: 'Load a game or make moves to review' }));
      return;
    }
    setError('');
    const conf = REVIEW_PROFILES[profile] || REVIEW_PROFILES.standard;
    try {
      const payload: Record<string, unknown> = {
        depth: conf.depth,
        movetime_ms: conf.movetime_ms,
      };
      if (game?.id) payload.game_id = game.id;
      else if (movesUci.length === 0) payload.fen = startFen;
      else payload.pgn = buildPgnText();
      const job = await api.post<ReviewJob>('/api/analysis/review', payload);
      setReviewJob(job);
      setReview(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  }

  async function importPgn() {
    if (!pgnInput.trim()) return;
    setImporting(true);
    try {
      const imported = await api.post<GameState>('/api/import/pgn', {
        pgn: pgnInput,
        player_id: getPlayerId(),
      });
      setImportOpen(false);
      setPgnInput('');
      navigate(`/analysis/${imported.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setImporting(false);
    }
  }

  function loadFen() {
    const value = fenInput.trim();
    if (!value) return;
    try {
      const chess = new Chess(value);
      const normalized = chess.fen();
      setGame(null);
      setStartFen(normalized);
      setMovesUci([]);
      setMovesSan([]);
      setCurrentPly(0);
      setReview(null);
      setReviewJob(null);
      setExploreMoves([]);
      setExploreSan([]);
      setEvalData(null);
      setImportOpen(false);
      setFenInput('');
      if (gameId) navigate('/analysis');
      setError('');
    } catch {
      setError(tr({ ru: 'Некорректная позиция FEN', en: 'Invalid FEN position' }));
    }
  }

  const movesForList: MoveDisplayItem[] = useMemo(() => {
    return movesSan.map((san, index) => {
      const reviewed = review?.moves?.[index];
      return {
        san,
        uci: movesUci[index],
        category: reviewed?.classification || null,
        evalText: reviewed?.eval_after?.text || null,
        cpLoss: reviewed?.cp_loss,
        accuracy: reviewed?.accuracy,
      };
    });
  }, [movesSan, movesUci, review]);

  const arrows: BoardArrow[] = useMemo(() => {
    if (!showArrow || !evalData?.best_move) return [];
    const uci = evalData.best_move.move_uci;
    return [{ from: uci.slice(0, 2), to: uci.slice(2, 4), color: 'green' }];
  }, [showArrow, evalData]);

  const evalInfo = evalData?.eval || reviewEvalAtPly || null;
  const reviewing = reviewJob?.status === 'queued' || reviewJob?.status === 'running';
  const coachComment = coachPly !== null ? commentMap[coachPly] || null : null;
  const coachLoading = coachPly !== null && !coachComment && commentLoadingIndex === coachPly;

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('analysis.title')}</h1>
          {game && (
            <p className="muted">
              {game.white_name} — {game.black_name}{' '}
              {game.result ? `· ${game.result}` : ''}{' '}
              {game.opening && `· ${tr(game.opening.name)}`}
            </p>
          )}
        </div>
        <div className="page-head-actions">
          <button type="button" className="btn btn-sm" onClick={() => setImportOpen(true)}>
            {t('analysis.import')}
          </button>
          <button type="button" className="btn btn-sm" onClick={() => copyText(currentFen, t('common.copied'))}>
            {t('analysis.copyFen')}
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => copyText(buildPgnText(), t('common.copied'))}
            disabled={!movesSan.length}
          >
            {t('analysis.copyPgn')}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {toast && <div className="toast">{toast}</div>}
      {loading && <div className="muted">{t('common.loading')}</div>}

      <div className="analysis-layout">
        <div className="analysis-board-col">
          <div className="analysis-board-wrap">
            <EvalBar evalInfo={evalInfo} orientation={orientation} />
            <div className="card board-card">
              <Board
                fen={currentFen}
                orientation={orientation}
                lastMove={currentLastMove}
                interactive={true}
                legalMoves={null}
                onMove={handleBoardMove}
                arrows={arrows}
                showCoordinates={settings?.coordinates ?? true}
                legalHighlight={settings?.legal_moves ?? true}
                autoPromote={settings?.auto_promote ?? false}
              />
            </div>
          </div>

          <div className="card nav-controls">
            <div className="nav-buttons">
              <button type="button" className="btn btn-sm" onClick={() => goToPly(0)} disabled={currentPly === 0 && exploreMoves.length === 0} title="Home">⏮</button>
              <button type="button" className="btn btn-sm" onClick={() => goToPly(currentPly - 1)} disabled={currentPly === 0 && exploreMoves.length === 0}>←</button>
              <span className="ply-counter">
                {currentPly} / {movesUci.length}
              </span>
              <button type="button" className="btn btn-sm" onClick={() => goToPly(currentPly + 1)} disabled={currentPly >= movesUci.length}>→</button>
              <button type="button" className="btn btn-sm" onClick={() => goToPly(movesUci.length)} disabled={currentPly >= movesUci.length} title="End">⏭</button>
            </div>
            <div className="nav-options">
              <button type="button" className="btn btn-sm" onClick={() => setOrientation((o) => (o === 'white' ? 'black' : 'white'))}>
                {t('common.flip')}
              </button>
              <label className="checkbox-row checkbox-sm">
                <input type="checkbox" checked={showArrow} onChange={(event) => updateShowArrow(event.target.checked)} />
                <span>{t('analysis.showArrow')}</span>
              </label>
            </div>
          </div>

          {exploreMoves.length > 0 && (
            <div className="alert alert-info explore-banner">
              <div>
                <strong>{t('analysis.freeMode')}:</strong>{' '}
                {exploreSan.join(' ')}
              </div>
              <button type="button" className="btn btn-sm" onClick={returnToGame}>
                {t('analysis.returnToGame')}
              </button>
            </div>
          )}
          {!movesUci.length && (
            <div className="muted small">
              {tr({
                ru: 'Делайте ходы на доске для свободного анализа или загрузите PGN/FEN.',
                en: 'Make moves on the board for free analysis or load PGN/FEN.',
              })}
            </div>
          )}
        </div>

        <div className="analysis-panel">
          <section className="card engine-card">
            <div className="card-head">
              <h2>{t('analysis.engine')}</h2>
              <div className="engine-meta">
                {evalData ? (
                  <>
                    <span className="badge">{evalData.engine_name}</span>
                    <span className="muted small">
                      {t('analysis.depth').split('/')[0]} {evalData.depth}
                    </span>
                    {evalData.cached && <span className="chip">{t('analysis.cached')}</span>}
                  </>
                ) : evalLoading ? (
                  <span className="muted small">{t('common.loading')}</span>
                ) : null}
              </div>
            </div>
            <div className="eval-headline">
              <strong className="eval-number">{evalData?.eval?.text || reviewEvalAtPly?.text || '—'}</strong>
              {evalData?.best_move && (
                <span className="muted">
                  {t('analysis.bestMove')}: <strong>{evalData.best_move.move_san}</strong>
                </span>
              )}
            </div>
            {evalData?.engine && evalData.engine !== 'stockfish' && (
              <div className="alert alert-warning small">{t('settings.engineFallback')}</div>
            )}
            <div className="engine-lines">
              {(evalData?.lines || []).map((line, index) => (
                <div className="engine-line" key={`${line.move_uci}-${index}`}>
                  <div className="engine-line-main">
                    <span className="engine-line-eval">{line.eval_text || line.eval?.text || ''}</span>
                    <strong>{line.move_san}</strong>
                    <span className="mono engine-pv">{(line.pv_san || []).slice(1, 9).join(' ')}</span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    title={t('analysis.bestMove')}
                    onClick={() => showToast(`${line.move_san}: ${(line.pv_san || []).join(' ')}`)}
                  >
                    PV
                  </button>
                </div>
              ))}
              {!evalData && !evalLoading && <div className="muted">{t('common.loading')}</div>}
            </div>
          </section>

          <section className="card review-card">
            <div className="card-head">
              <h2>{t('analysis.review')}</h2>
              <div className="review-controls">
                <select className="input input-sm" value={profile} onChange={(event) => setProfile(event.target.value)}>
                  {Object.entries(REVIEW_PROFILES).map(([key, conf]) => (
                    <option key={key} value={key}>{t(conf.labelKey)}</option>
                  ))}
                </select>
                <button type="button" className="btn btn-sm btn-primary" onClick={startReview} disabled={reviewing || (!movesUci.length && !gameId)}>
                  {reviewing ? t('analysis.reviewing') : review ? t('analysis.reanalyze') : t('analysis.review')}
                </button>
              </div>
            </div>
            {reviewing && (
              <div className="review-progress">
                <div className="progress-bar">
                  <div className="progress-fill" style={{ width: `${reviewJob?.progress || 0}%` }} />
                </div>
                <div className="muted small">{reviewJob?.progress || 0}%</div>
              </div>
            )}
            {review && (
              <>
                <div className="accuracy-grid">
                  <div className="accuracy-card">
                    <span className="muted small">{t('analysis.accuracyWhite')}</span>
                    <strong>{review.summary.accuracy_white !== null ? `${review.summary.accuracy_white}%` : '—'}</strong>
                  </div>
                  <div className="accuracy-card">
                    <span className="muted small">{t('analysis.accuracyBlack')}</span>
                    <strong>{review.summary.accuracy_black !== null ? `${review.summary.accuracy_black}%` : '—'}</strong>
                  </div>
                </div>
                <div className="review-counts">
                  {(['white', 'black'] as const).map((side) => (
                    <div key={side} className="counts-column">
                      <div className="muted small">{side === 'white' ? t('history.white') : t('history.black')}</div>
                      <div className="counts-row">
                        {CLASSIFICATIONS_FOR_UI.map((cat) => (
                          <div className="count-item" key={cat}>
                            <StrengthBadge category={cat} />
                            <span>{review.summary.counts[side][cat]}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
                {review.opening && (
                  <div className="muted small">
                    {t('history.opening')}: <strong>{tr(review.opening.name)}</strong> ({review.opening.eco})
                  </div>
                )}
                <div className="muted small">
                  {t('analysis.reviewedBy')}: {review.engine_name} · {formatSeconds(review.movetime_ms)} · {review.summary.total_moves} ply
                </div>
                <EvalGraph review={review} currentPly={currentPly} onSelect={(index) => goToPly(index)} />
              </>
            )}
            {!review && !reviewing && (
              <div className="muted">
                {game && game.accuracy_white !== null
                  ? tr({ ru: 'Запустите новый обзор или загрузите партию с готовым обзором.', en: 'Run a new review or load a game with an existing review.' })
                  : t('analysis.noReview')}
              </div>
            )}
          </section>

          {review && commentaryEnabled && (
            <CoachPanel
              comment={coachComment}
              loading={coachLoading}
              error={commentError}
              voiceError={voiceError}
              speaking={coachPly !== null && speakingKey === String(coachPly)}
              onSpeak={
                coachComment && coachPly !== null
                  ? () => {
                      void speakCommentNow(String(coachPly), commentarySpeechText(coachComment));
                    }
                  : undefined
              }
              onStop={stopSpeech}
              hint={coachPly === null ? t('coach.noMoveAnalysis') : undefined}
            />
          )}

          <section className="card moves-card">
            <div className="card-head">
              <h2>{t('analysis.movesHistory')}</h2>
            </div>
            <MoveList
              moves={movesForList}
              currentIndex={currentPly > 0 ? currentPly - 1 : null}
              onSelect={(ply) => goToPly(ply + 1)}
              emptyText={t('play.noMoves')}
            />
          </section>
        </div>
      </div>

      {importOpen && (
        <Modal title={t('analysis.import')} onClose={() => setImportOpen(false)} wide>
          <div className="tabs tabs-sm">
            <button type="button" className={`tab ${importTab === 'pgn' ? 'tab-active' : ''}`} onClick={() => setImportTab('pgn')}>
              {t('analysis.importPgn')}
            </button>
            <button type="button" className={`tab ${importTab === 'fen' ? 'tab-active' : ''}`} onClick={() => setImportTab('fen')}>
              {t('analysis.loadFen')}
            </button>
          </div>
          {importTab === 'pgn' ? (
            <textarea
              className="input textarea mono"
              rows={10}
              placeholder={t('analysis.pgnPlaceholder')}
              value={pgnInput}
              onChange={(event) => setPgnInput(event.target.value)}
            />
          ) : (
            <textarea
              className="input textarea mono"
              rows={4}
              placeholder={t('analysis.fenPlaceholder')}
              value={fenInput}
              onChange={(event) => setFenInput(event.target.value)}
            />
          )}
          <div className="modal-actions">
            <button type="button" className="btn btn-ghost" onClick={() => setImportOpen(false)}>
              {t('common.cancel')}
            </button>
            {importTab === 'pgn' ? (
              <button type="button" className="btn btn-primary" onClick={importPgn} disabled={importing || !pgnInput.trim()}>
                {importing ? t('common.loading') : t('analysis.importPgn')}
              </button>
            ) : (
              <button type="button" className="btn btn-primary" onClick={loadFen} disabled={!fenInput.trim()}>
                {t('analysis.loadFen')}
              </button>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}

function EvalGraph({
  review,
  currentPly,
  onSelect,
}: {
  review: ReviewResult;
  currentPly: number;
  onSelect: (index: number) => void;
}) {
  const points = review.eval_graph || [];
  if (points.length === 0) return null;
  const width = 420;
  const height = 110;
  const padY = 8;
  const xFor = (index: number) => (points.length === 1 ? width / 2 : (index / (points.length - 1)) * width);
  const yFor = (winPct: number) => padY + (1 - Math.max(0, Math.min(100, winPct)) / 100) * (height - padY * 2);
  const coords = points.map((point) => ({
    x: xFor(point.index),
    y: yFor(point.eval.white_win_pct),
    index: point.index,
    white: point.eval.white_win_pct >= 50,
    text: point.eval.text,
  }));
  const polyline = coords.map((point) => `${point.x},${point.y}`).join(' ');
  const area = `0,${height} ${polyline} ${width},${height}`;
  const activePoint = coords.find((point) => point.index === currentPly);
  return (
    <div className="eval-graph-wrap">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="eval-graph"
        preserveAspectRatio="none"
        role="img"
        aria-label="Evaluation graph"
      >
        <line x1="0" y1={height / 2} x2={width} y2={height / 2} className="graph-midline" />
        <polygon points={area} className="graph-area" />
        <polyline points={polyline} className="graph-line" fill="none" />
        {coords.map((point) => (
          <circle
            key={point.index}
            cx={point.x}
            cy={point.y}
            r={activePoint && activePoint.index === point.index ? 4.2 : 2.4}
            className={`graph-point ${activePoint && activePoint.index === point.index ? 'graph-point-active' : ''}`}
            onClick={() => onSelect(point.index)}
          >
            <title>{`${point.index === 0 ? 'start' : point.index}: ${point.text}`}</title>
          </circle>
        ))}
      </svg>
    </div>
  );
}
