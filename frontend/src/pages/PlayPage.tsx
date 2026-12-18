import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { api, ApiError, getPlayerId } from '../api';
import { useI18n } from '../i18n';
import Board from '../components/Board';
import Clock from '../components/Clock';
import CoachPanel from '../components/CoachPanel';
import EvalBar from '../components/EvalBar';
import MoveList, { type MoveDisplayItem } from '../components/MoveList';
import { GameOverModal } from '../components/Modal';
import { commentarySpeechText, fetchMoveCommentary, qualityPayload } from '../coach';
import { useLiveRemaining, useTts } from '../hooks';
import { playSound } from '../sound';
import type { EngineEvalResponse, GameState, MoveCommentary, MoveQualityResult, RoomCreateResponse, Settings } from '../types';
import { ALL_SQUARES, TIME_PRESETS, goalText, modeText, resultText, timeControlFromPreset } from '../utils';

type Tab = 'bot' | 'local' | 'online';

export default function PlayPage() {
  const { t, bi, lang } = useI18n();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [tab, setTab] = useState<Tab>(() => {
    const param = searchParams.get('tab');
    return param === 'local' || param === 'online' ? param : 'bot';
  });
  const [settings, setSettings] = useState<Settings | null>(null);
  const [game, setGame] = useState<GameState | null>(null);
  const [syncedAt, setSyncedAt] = useState(Date.now());
  const [orientation, setOrientation] = useState<'white' | 'black'>('white');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [thinking, setThinking] = useState(false);
  const [liveEval, setLiveEval] = useState(true);
  const [evalData, setEvalData] = useState<EngineEvalResponse | null>(null);
  const [qualityMap, setQualityMap] = useState<Record<number, MoveQualityResult>>({});
  const [commentMap, setCommentMap] = useState<Record<number, MoveCommentary>>({});
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [commentError, setCommentError] = useState('');
  const [showResult, setShowResult] = useState(false);

  const [playerName, setPlayerName] = useState(() => localStorage.getItem('chess_trainer_nickname') || 'Player');
  const [color, setColor] = useState<'white' | 'black' | 'random'>('white');
  const [botLevel, setBotLevel] = useState(3);
  const [presetId, setPresetId] = useState('unlimited');
  const [roomCodeInput, setRoomCodeInput] = useState('');

  const qualityRef = useRef<Record<number, MoveQualityResult>>({});
  const commentRef = useRef<Record<number, MoveCommentary>>({});
  const activeGameRef = useRef<string | null>(null);
  const prevStatusRef = useRef<string | null>(null);
  const prevMoveCountRef = useRef(0);
  const toastTimerRef = useRef<number | null>(null);

  function showToast(message: string) {
    setToast(message);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(''), 3500);
  }

  const commentaryEnabled = settings?.commentary_enabled ?? true;
  const voiceEnabled = settings?.commentary_voice ?? true;
  const showBestArrow = settings?.show_best_move_arrow ?? true;
  const {
    speakingKey,
    voiceError,
    clearVoiceError,
    speakNow: speakCommentNow,
    stop: stopSpeech,
  } = useTts(lang);

  function updateShowBestArrow(next: boolean) {
    setSettings((prev) => (prev ? { ...prev, show_best_move_arrow: next } : prev));
    api.put('/api/settings', { show_best_move_arrow: next }).catch(() => undefined);
  }

  useEffect(() => {
    api
      .get<Settings>('/api/settings')
      .then((st) => {
        setSettings(st);
        setLiveEval(st.show_live_eval);
        if (st.nickname) setPlayerName((prev) => prev || st.nickname);
      })
      .catch(() => undefined);
  }, []);

  async function loadGameById(id: string) {
    setLoading(true);
    try {
      const loaded = await api.get<GameState>(`/api/games/${id}`);
      applyGame(loaded, false);
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  function applyGame(next: GameState, isNewActive: boolean) {
    setGame(next);
    setSyncedAt(Date.now());
    if (isNewActive) activeGameRef.current = next.id;
    const defaultOrientation =
      next.local_side || (next.mode === 'online' ? 'white' : 'white');
    setOrientation(defaultOrientation);
    const map: Record<number, MoveQualityResult> = {};
    if (next.review && next.review.moves) {
      for (const move of next.review.moves) map[move.ply] = move;
    }
    qualityRef.current = map;
    setQualityMap(map);
    commentRef.current = {};
    setCommentMap({});
    setSelectedPly(null);
    setCommentError('');
    stopSpeech();
    setEvalData(null);
    setThinking(false);
    setShowResult(false);
    prevStatusRef.current = next.status;
    prevMoveCountRef.current = next.moves_uci.length;
  }

  useEffect(() => {
    const gameId = searchParams.get('game');
    if (gameId) {
      loadGameById(gameId);
    }
    const tabParam = searchParams.get('tab');
    if (tabParam === 'online' || tabParam === 'local' || tabParam === 'bot') setTab(tabParam);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const activeSideMs = game?.timed && game?.status === 'active'
    ? (game.turn === 'white' ? game.white_ms : game.black_ms)
    : null;
  const activeRemaining = useLiveRemaining(activeSideMs, Boolean(game?.status === 'active' && game?.timed), syncedAt);

  useEffect(() => {
    if (!game || game.status !== 'active' || !game.timed) return;
    if (activeRemaining === null || activeRemaining > 0) return;
    let stopped = false;
    const check = async () => {
      try {
        const fresh = await api.get<GameState>(`/api/games/${game.id}`);
        if (!stopped) {
          setGame(fresh);
          setSyncedAt(Date.now());
        }
      } catch {
        // ignore transient errors; next tick retries
      }
    };
    void check();
    const timer = window.setInterval(check, 900);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeRemaining !== null && activeRemaining <= 0, game?.id, game?.status]);

  useEffect(() => {
    if (!game) return;
    if (prevStatusRef.current !== 'finished' && game.status === 'finished') {
      setShowResult(true);
      if (settings?.sound) playSound('end');
    }
    prevStatusRef.current = game.status;
  }, [game?.status, settings?.sound]);

  useEffect(() => {
    if (!game) return;
    const count = game.moves_uci.length;
    if (count > prevMoveCountRef.current && settings?.sound) {
      if (game.in_check) playSound('check');
      else playSound('move');
    }
    prevMoveCountRef.current = count;
  }, [game?.moves_uci.length, game?.in_check, settings?.sound]);

  useEffect(() => {
    if (!game || (!liveEval && !commentaryEnabled) || game.mode === 'online' || game.mode === 'import') return;
    if (game.status !== 'active' && activeGameRef.current !== game.id) return;
    let cancelled = false;
    const gameId = game.id;
    const moves = game.move_history;
    const openingName = game.opening ? bi(game.opening.name) : null;
    let lastPlayerPly = -1;
    for (let k = moves.length - 1; k >= 0; k -= 1) {
      if (game.mode === 'local' || moves[k].side === game.local_side) {
        lastPlayerPly = k;
        break;
      }
    }
    (async () => {
      for (let i = 0; i < moves.length; i += 1) {
        const move = moves[i];
        if (!move.fen_before) continue;
        let quality = qualityRef.current[i];
        if (!quality) {
          try {
            quality = await api.post<MoveQualityResult>('/api/engine/move-quality', {
              fen_before: move.fen_before,
              uci: move.uci,
              movetime_ms: 140,
            });
          } catch {
            continue;
          }
          if (cancelled) return;
          if (activeGameRef.current !== gameId && game.status !== 'active') return;
          qualityRef.current = { ...qualityRef.current, [i]: quality };
          setQualityMap({ ...qualityRef.current });
        }
        if (!commentaryEnabled || commentRef.current[i]) continue;
        const isPlayerMove = game.mode === 'local' || move.side === game.local_side;
        if (!isPlayerMove) continue;
        try {
          const comment = await fetchMoveCommentary({
            fen_before: move.fen_before,
            uci: move.uci,
            ply: i,
            move_number: move.move_number,
            side: move.side,
            language: lang,
            opening_name: openingName,
            quality: qualityPayload(quality),
          });
          if (cancelled) return;
          if (activeGameRef.current !== gameId && game.status !== 'active') return;
          commentRef.current = { ...commentRef.current, [i]: comment };
          setCommentMap({ ...commentRef.current });
          if (i === lastPlayerPly) {
            setSelectedPly(i);
            setCommentError('');
            if (voiceEnabled) void speakCommentNow(String(i), commentarySpeechText(comment));
          }
        } catch {
          if (!cancelled && i === lastPlayerPly) setCommentError(t('coach.error'));
          continue;
        }
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [game?.id, game?.moves_uci.length, liveEval, commentaryEnabled, voiceEnabled, lang]);

  useEffect(() => {
    if (!game || !liveEval || game.mode === 'import') {
      setEvalData(null);
      return;
    }
    const fen = game.fen;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api
        .post<EngineEvalResponse>(
          '/api/engine/eval',
          { fen, movetime_ms: 220, multipv: 2 },
          controller.signal,
        )
        .then((data) => {
          if (!controller.signal.aborted) setEvalData(data);
        })
        .catch(() => undefined);
    }, 180);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [game?.fen, liveEval, game?.mode]);

  const preset = TIME_PRESETS.find((item) => item.id === presetId) || TIME_PRESETS[0];

  async function startGame() {
    setLoading(true);
    setError('');
    try {
      const created = await api.post<GameState>('/api/games', {
        mode: tab === 'local' ? 'local' : 'bot',
        color: tab === 'local' ? 'white' : color,
        bot_level: botLevel,
        time_control: timeControlFromPreset(preset),
        player_name: playerName || 'Player',
        player_id: getPlayerId(),
      });
      applyGame(created, true);
      setSearchParams({ game: created.id }, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function createOnlineRoom() {
    setLoading(true);
    setError('');
    try {
      const res = await api.post<RoomCreateResponse>('/api/rooms', {
        player_name: playerName || 'Player',
        player_id: getPlayerId(),
        color,
        time_control: timeControlFromPreset(preset),
      });
      sessionStorage.setItem(`chess_room_token_${res.code}`, res.host_token);
      navigate(`/room/${res.code}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  function joinRoom() {
    const code = roomCodeInput.trim().toUpperCase();
    if (!code) return;
    navigate(`/room/${code}`);
  }

  async function handleMove(move: { from: string; to: string; promotion?: string }) {
    if (!game || game.status !== 'active' || thinking) return;
    const isLocal = game.mode === 'local';
    const canMove = isLocal || game.local_side === game.turn;
    if (!canMove) return;
    setThinking(true);
    try {
      const updated = await api.post<GameState>(`/api/games/${game.id}/move`, move);
      setGame(updated);
      setSyncedAt(Date.now());
      setThinking(false);
      setError('');
      setSelectedPly(null);
      setCommentError('');
    } catch (err) {
      setThinking(false);
      const message = err instanceof ApiError ? err.message : String(err);
      showToast(message);
      try {
        const fresh = await api.get<GameState>(`/api/games/${game.id}`);
        setGame(fresh);
        setSyncedAt(Date.now());
      } catch {
        // ignore
      }
    }
  }

  async function resign() {
    if (!game) return;
    if (!window.confirm(t('play.resign') + '?')) return;
    try {
      const updated = await api.post<GameState>(`/api/games/${game.id}/resign`, {});
      setGame(updated);
      setSyncedAt(Date.now());
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : String(err));
    }
  }

  async function offerDraw() {
    if (!game) return;
    try {
      const updated = await api.post<GameState>(`/api/games/${game.id}/draw`, { action: 'offer' });
      setGame(updated);
      setSyncedAt(Date.now());
      if (updated.draw_offer_result === 'accepted') showToast(t('play.drawAccepted'));
      else if (updated.draw_offer_result === 'declined') showToast(t('play.drawDeclined'));
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : String(err));
    }
  }

  async function claimDraw() {
    if (!game) return;
    try {
      const updated = await api.post<GameState>(`/api/games/${game.id}/claim-draw`);
      setGame(updated);
      setSyncedAt(Date.now());
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : String(err));
    }
  }

  async function undo() {
    if (!game) return;
    try {
      const updated = await api.post<GameState>(`/api/games/${game.id}/undo`);
      const newMap: Record<number, MoveQualityResult> = {};
      Object.entries(qualityRef.current).forEach(([key, value]) => {
        if (Number(key) < updated.moves_uci.length) newMap[Number(key)] = value;
      });
      qualityRef.current = newMap;
      setQualityMap(newMap);
      const newComments: Record<number, MoveCommentary> = {};
      Object.entries(commentRef.current).forEach(([key, value]) => {
        if (Number(key) < updated.moves_uci.length) newComments[Number(key)] = value;
      });
      commentRef.current = newComments;
      setCommentMap(newComments);
      setSelectedPly(null);
      setCommentError('');
      stopSpeech();
      setGame(updated);
      setSyncedAt(Date.now());
      setShowResult(false);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : String(err));
    }
  }

  function resetToSetup() {
    stopSpeech();
    setGame(null);
    setEvalData(null);
    qualityRef.current = {};
    setQualityMap({});
    commentRef.current = {};
    setCommentMap({});
    setSelectedPly(null);
    setCommentError('');
    setShowResult(false);
    activeGameRef.current = null;
    setSearchParams({}, { replace: true });
    setError('');
  }

  function newGame() {
    if (game?.status === 'active' && game.moves_uci.length > 0) {
      if (!window.confirm(t('play.newGame') + '?')) return;
    }
    resetToSetup();
  }

  async function copyPgn() {
    if (!game) return;
    try {
      await navigator.clipboard.writeText(game.pgn);
      showToast(t('common.copied'));
    } catch {
      showToast(t('common.copied'));
    }
  }

  const moveItems: MoveDisplayItem[] = useMemo(() => {
    if (!game) return [];
    return game.move_history.map((move, index) => {
      const quality = qualityMap[index];
      return {
        san: move.san,
        uci: move.uci,
        category: quality?.classification || null,
        evalText: quality?.eval_after?.text || null,
        cpLoss: quality?.cp_loss,
        accuracy: quality?.accuracy,
      };
    });
  }, [game, qualityMap]);

  const lastQuality = useMemo(() => {
    if (!game || game.moves_uci.length === 0) return null;
    return qualityMap[game.moves_uci.length - 1] || null;
  }, [game, qualityMap]);

  const latestPlayerPly = useMemo(() => {
    if (!game) return null;
    for (let i = game.move_history.length - 1; i >= 0; i -= 1) {
      const move = game.move_history[i];
      if (game.mode === 'local' || move.side === game.local_side) return i;
    }
    return null;
  }, [game]);

  const isPlayerPly = (ply: number): boolean => {
    if (!game) return false;
    const move = game.move_history[ply];
    return Boolean(move && (game.mode === 'local' || move.side === game.local_side));
  };

  const displayedPly = selectedPly !== null && game && selectedPly < game.move_history.length ? selectedPly : latestPlayerPly;
  const displayedComment = displayedPly !== null ? commentMap[displayedPly] || null : null;
  const coachLoading = Boolean(
    game &&
      commentaryEnabled &&
      displayedPly !== null &&
      isPlayerPly(displayedPly) &&
      !displayedComment &&
      !commentError,
  );
  const coachHint = !game || displayedPly === null
    ? t('coach.noMove')
    : !displayedComment && !coachLoading && !commentError
      ? t('coach.onlyOwnMoves')
      : undefined;

  const evalInfo = evalData?.eval || lastQuality?.eval_after || null;

  const bottomSide = orientation;
  const topSide = orientation === 'white' ? 'black' : 'white';
  const localSide = game?.local_side;

  function playerNameFor(side: 'white' | 'black'): string {
    if (!game) return '';
    if (game.mode === 'local') return t(side === 'white' ? 'play.color.white' : 'play.color.black');
    return side === 'white' ? game.white_name : game.black_name;
  }

  function isPerspectiveBot(side: 'white' | 'black'): boolean {
    if (!game) return false;
    if (game.mode === 'bot' || game.mode === 'endgame') return game.bot_color === side;
    return false;
  }

  function perspectiveForResult(): 'white' | 'black' | null {
    if (!game) return null;
    if (game.local_side) return game.local_side;
    return null;
  }

  const canInteract = Boolean(
    game &&
      game.status === 'active' &&
      !thinking &&
      (game.mode === 'local' || game.local_side === game.turn),
  );

  const turnLabel = !game
    ? ''
    : game.status !== 'active'
      ? resultText(game.result, lang)
      : thinking
        ? t('play.thinking')
        : game.mode === 'local'
          ? t(game.turn === 'white' ? 'play.color.white' : 'play.color.black')
          : game.local_side === game.turn
            ? t('play.yourTurn')
            : t('play.opponentTurn');

  const engineLines = evalData?.lines?.slice(0, 2) || [];

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('play.title')}</h1>
          {game && (
            <p className="muted">
              {modeText(game.mode, lang)} · {game.time_control.label}
              {game.opening && ` · ${bi(game.opening.name)}`}
            </p>
          )}
        </div>
        {game && (
          <div className="page-head-actions">
            <button type="button" className="btn btn-sm" onClick={() => setOrientation((o) => (o === 'white' ? 'black' : 'white'))}>
              {t('common.flip')}
            </button>
            <button type="button" className="btn btn-sm" onClick={newGame}>
              {t('play.newGame')}
            </button>
          </div>
        )}
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {toast && <div className="toast">{toast}</div>}

      {!game ? (
        <div className="play-setup">
          <div className="tabs">
            <button type="button" className={`tab ${tab === 'bot' ? 'tab-active' : ''}`} onClick={() => setTab('bot')}>
              {t('play.tab.bot')}
            </button>
            <button type="button" className={`tab ${tab === 'local' ? 'tab-active' : ''}`} onClick={() => setTab('local')}>
              {t('play.tab.local')}
            </button>
            <button type="button" className={`tab ${tab === 'online' ? 'tab-active' : ''}`} onClick={() => setTab('online')}>
              {t('play.tab.online')}
            </button>
          </div>

          {tab === 'online' ? (
            <div className="online-setup-grid">
              <section className="card setup-card">
                <h2>{t('play.createRoom')}</h2>
                <label className="field">
                  <span>{t('play.name')}</span>
                  <input className="input" value={playerName} maxLength={40} onChange={(event) => setPlayerName(event.target.value)} />
                </label>
                <label className="field">
                  <span>{t('play.color')}</span>
                  <select className="input" value={color} onChange={(event) => setColor(event.target.value as typeof color)}>
                    <option value="white">{t('play.color.white')}</option>
                    <option value="black">{t('play.color.black')}</option>
                    <option value="random">{t('play.color.random')}</option>
                  </select>
                </label>
                <label className="field">
                  <span>{t('play.time')}</span>
                  <select className="input" value={presetId} onChange={(event) => setPresetId(event.target.value)}>
                    {TIME_PRESETS.map((item) => (
                      <option key={item.id} value={item.id}>{item.label}</option>
                    ))}
                  </select>
                </label>
                <button type="button" className="btn btn-primary" onClick={createOnlineRoom} disabled={loading}>
                  {loading ? t('common.loading') : t('play.createRoom')}
                </button>
              </section>
              <section className="card setup-card">
                <h2>{t('play.joinRoom')}</h2>
                <p className="muted">{t('play.enterCode')}</p>
                <input
                  className="input input-code"
                  placeholder="ABC123"
                  maxLength={8}
                  value={roomCodeInput}
                  onChange={(event) => setRoomCodeInput(event.target.value.toUpperCase())}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') joinRoom();
                  }}
                />
                <button type="button" className="btn" onClick={joinRoom} disabled={!roomCodeInput.trim()}>
                  {t('play.join')}
                </button>
              </section>
            </div>
          ) : (
            <section className="card setup-card setup-card-wide">
              <div className="setup-grid">
                <label className="field">
                  <span>{t('play.name')}</span>
                  <input className="input" value={playerName} maxLength={40} onChange={(event) => setPlayerName(event.target.value)} />
                </label>
                {tab === 'bot' && (
                  <>
                    <label className="field">
                      <span>{t('play.color')}</span>
                      <select className="input" value={color} onChange={(event) => setColor(event.target.value as typeof color)}>
                        <option value="white">{t('play.color.white')}</option>
                        <option value="black">{t('play.color.black')}</option>
                        <option value="random">{t('play.color.random')}</option>
                      </select>
                    </label>
                    <label className="field">
                      <span>{t('play.level')}: {botLevel}</span>
                      <input
                        type="range"
                        min={1}
                        max={10}
                        value={botLevel}
                        onChange={(event) => setBotLevel(Number(event.target.value))}
                      />
                      <div className="level-scale">
                        {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) => (
                          <span key={n} className={n <= botLevel ? 'level-on' : ''}>{n}</span>
                        ))}
                      </div>
                    </label>
                  </>
                )}
                <label className="field">
                  <span>{t('play.time')}</span>
                  <select className="input" value={presetId} onChange={(event) => setPresetId(event.target.value)}>
                    {TIME_PRESETS.map((item) => (
                      <option key={item.id} value={item.id}>{item.label}</option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="setup-note muted small">
                {tab === 'bot'
                  ? t('settings.showLiveEval')
                  : t('play.tab.local')}
              </div>
              <button type="button" className="btn btn-primary btn-lg" onClick={startGame} disabled={loading}>
                {loading ? t('common.loading') : t('play.start')}
              </button>
            </section>
          )}
        </div>
      ) : (
        <div className="game-layout">
          <div className="game-board-col">
            <EvalBar evalInfo={liveEval ? evalInfo : null} orientation={orientation} />
            <div className="game-board-area">
              <div className="player-row">
                <div className="player-info">
                  <span className={`avatar ${isPerspectiveBot(topSide) ? 'avatar-bot' : ''}`}>
                    {playerNameFor(topSide).slice(0, 1).toUpperCase()}
                  </span>
                  <div>
                    <strong>{playerNameFor(topSide)}</strong>
                    {game.mode === 'bot' || game.mode === 'endgame' ? (
                      <div className="muted small">{isPerspectiveBot(topSide) ? `${t('play.bot')} · L${game.bot_level}` : ''}</div>
                    ) : null}
                  </div>
                </div>
                <Clock
                  ms={topSide === 'white' ? game.white_ms : game.black_ms}
                  active={game.status === 'active' && game.turn === topSide}
                  syncedAt={syncedAt}
                  timed={game.timed}
                />
              </div>

              <div className="card board-card">
                <Board
                  fen={game.fen}
                  orientation={orientation}
                  lastMove={game.last_move}
                  interactive={canInteract}
                  legalMoves={game.legal_moves}
                  onMove={handleMove}
                  arrows={
                    liveEval && showBestArrow && evalData?.best_move && game.status === 'active'
                      ? [{ from: evalData.best_move.move_uci.slice(0, 2), to: evalData.best_move.move_uci.slice(2, 4), color: 'green' as const }]
                      : []
                  }
                  showCoordinates={settings?.coordinates ?? true}
                  legalHighlight={settings?.legal_moves ?? true}
                  autoPromote={settings?.auto_promote ?? false}
                />
              </div>

              <div className="player-row">
                <div className="player-info">
                  <span className={`avatar ${isPerspectiveBot(bottomSide) ? 'avatar-bot' : ''}`}>
                    {playerNameFor(bottomSide).slice(0, 1).toUpperCase()}
                  </span>
                  <div>
                    <strong>{playerNameFor(bottomSide)}</strong>
                    {game.mode === 'bot' || game.mode === 'endgame' ? (
                      <div className="muted small">{isPerspectiveBot(bottomSide) ? `${t('play.bot')} · L${game.bot_level}` : ''}</div>
                    ) : null}
                  </div>
                </div>
                <Clock
                  ms={bottomSide === 'white' ? game.white_ms : game.black_ms}
                  active={game.status === 'active' && game.turn === bottomSide}
                  syncedAt={syncedAt}
                  timed={game.timed}
                />
              </div>
            </div>
          </div>

          <aside className="game-panel">
            <div className="card game-status-card">
              <div className="status-line">
                <span className={`status-dot ${game.status === 'active' ? (game.turn === localSide || game.mode === 'local' ? 'dot-green' : 'dot-amber') : 'dot-gray'}`} />
                <strong>{turnLabel}</strong>
                {game.in_check && game.status === 'active' && <span className="badge badge-danger">{t('board.check')}</span>}
              </div>
              {game.opening && (
                <div className="muted small">
                  {bi(game.opening.name)} {game.opening.eco ? `(${game.opening.eco})` : ''}
                </div>
              )}
              {game.status === 'finished' && (
                <div className="result-line">
                  <strong>{resultText(game.result, lang)}</strong>
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => navigate(`/analysis/${game.id}`)}>
                    {t('play.review')}
                  </button>
                </div>
              )}
            </div>

            {game.endgame && (
              <div className="card endgame-panel">
                <div className="panel-subtitle">{t('play.endgameGoal')}</div>
                <div className="endgame-title">{bi(game.endgame.title)}</div>
                <div className="endgame-goal">
                  <span className="badge">{goalText(game.endgame.goal, lang)}</span>
                  <span className="muted small">
                    {t('play.endgameMoves')}: {game.endgame.player_moves}/{game.endgame.max_moves}
                  </span>
                </div>
                {game.endgame.hint && (
                  <div className="muted small">
                    <strong>{t('play.endgameHint')}:</strong> {bi(game.endgame.hint)}
                  </div>
                )}
                {game.endgame.status !== 'ongoing' && (
                  <div className={`alert ${game.endgame.status === 'success' ? 'alert-success' : 'alert-error'}`}>
                    {game.endgame.status === 'success' ? t('play.endgameSuccess') : t('play.endgameFailed')}
                  </div>
                )}
              </div>
            )}

            {commentaryEnabled && (
            <CoachPanel
              comment={displayedComment}
              loading={coachLoading}
              error={commentError}
              voiceError={voiceError}
              speaking={displayedPly !== null && speakingKey === String(displayedPly)}
              onSpeak={
                displayedComment && displayedPly !== null
                  ? () => {
                      void speakCommentNow(String(displayedPly), commentarySpeechText(displayedComment));
                    }
                  : undefined
              }
              onStop={stopSpeech}
              hint={coachHint}
            />
            )}

            <div className="card">
              <div className="card-head">
                <div className="panel-subtitle">{t('play.moves')}</div>
                <div className="card-head-toggles">
                  <label className="checkbox-row checkbox-sm">
                    <input type="checkbox" checked={liveEval} onChange={(event) => setLiveEval(event.target.checked)} />
                    <span>{t('play.eval')}</span>
                  </label>
                  <label className="checkbox-row checkbox-sm">
                    <input
                      type="checkbox"
                      checked={showBestArrow}
                      onChange={(event) => updateShowBestArrow(event.target.checked)}
                    />
                    <span>{t('play.showBestArrow')}</span>
                  </label>
                </div>
              </div>
              <MoveList
                moves={moveItems}
                currentIndex={displayedPly}
                onSelect={(ply) => {
                  setSelectedPly(ply);
                  setCommentError('');
                  clearVoiceError();
                }}
                emptyText={t('play.noMoves')}
              />
            </div>

            {liveEval && engineLines.length > 0 && (
              <div className="card engine-lines-card">
                <div className="card-head">
                  <div className="panel-subtitle">{t('play.engineLines')}</div>
                  <span className="muted small">{evalData?.engine_name}</span>
                </div>
                {engineLines.map((line, index) => (
                  <div className="engine-line" key={`${line.move_uci}-${index}`}>
                    <span className="engine-line-eval">{line.eval_text || line.eval?.text || ''}</span>
                    <span className="mono">{line.pv_san.slice(0, 6).join(' ')}</span>
                  </div>
                ))}
                {evalData?.engine !== 'stockfish' && (
                  <div className="muted small">{t('settings.engineFallback')}</div>
                )}
              </div>
            )}

            <div className="card controls-card">
              {game.status === 'active' ? (
                <>
                  <div className="controls-row">
                    <button type="button" className="btn btn-sm" onClick={() => setOrientation((o) => (o === 'white' ? 'black' : 'white'))}>
                      {t('play.flipBoard')}
                    </button>
                    {(game.mode === 'local' || game.mode === 'bot') && (
                      <button type="button" className="btn btn-sm" onClick={undo} disabled={game.moves_uci.length === 0}>
                        {t('play.undo')}
                      </button>
                    )}
                    {game.claimable_draw && (
                      <button type="button" className="btn btn-sm" onClick={claimDraw}>
                        {t('play.claimDraw')}
                      </button>
                    )}
                    <button type="button" className="btn btn-sm" onClick={offerDraw}>
                      {t('play.offerDraw')}
                    </button>
                    <button type="button" className="btn btn-sm btn-danger-ghost" onClick={resign}>
                      {t('play.resign')}
                    </button>
                  </div>
                  {game.mode === 'endgame' && (
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => navigate('/endgames')}>
                      ← {t('play.backToEndgames')}
                    </button>
                  )}
                </>
              ) : (
                <div className="controls-row">
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => navigate(`/analysis/${game.id}`)}>
                    {t('play.review')}
                  </button>
                  <button type="button" className="btn btn-sm" onClick={copyPgn}>
                    {t('play.copyPgn')}
                  </button>
                  <button type="button" className="btn btn-sm" onClick={newGame}>
                    {t('play.newGame')}
                  </button>
                  {game.mode === 'endgame' && (
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => navigate('/endgames')}>
                      ← {t('play.backToEndgames')}
                    </button>
                  )}
                </div>
              )}
            </div>
          </aside>
        </div>
      )}

      {game && showResult && (
        <GameOverModal
          game={game}
          perspective={perspectiveForResult()}
          onClose={() => setShowResult(false)}
          onReview={game.mode !== 'endgame' ? () => navigate(`/analysis/${game.id}`) : undefined}
          onNewGame={newGame}
        />
      )}

      {loading && !game && <div className="muted">{t('common.loading')}</div>}
      {ALL_SQUARES.length === 0 && <span />}
    </div>
  );
}
