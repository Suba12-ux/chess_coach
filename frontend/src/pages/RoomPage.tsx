import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api, ApiError, getPlayerId, wsUrl } from '../api';
import { useI18n } from '../i18n';
import Board from '../components/Board';
import Clock from '../components/Clock';
import CoachPanel from '../components/CoachPanel';
import MoveList, { type MoveDisplayItem } from '../components/MoveList';
import { GameOverModal } from '../components/Modal';
import { commentarySpeechText, fetchMoveCommentary, qualityPayload } from '../coach';
import { useLiveRemaining, useTts } from '../hooks';
import { playSound } from '../sound';
import type { GameState, MoveCommentary, MoveQualityResult, RoomInfo, Settings, Side } from '../types';
import { resultText } from '../utils';

type Role = 'host' | 'guest' | 'spectator';

interface WsStateMessage {
  type: 'state';
  room: RoomInfo;
  game: GameState | null;
  server_time: number;
}

export default function RoomPage() {
  const { code: codeParam } = useParams();
  const code = (codeParam || '').toUpperCase();
  const navigate = useNavigate();
  const { t, bi, lang } = useI18n();
  const tx = (ru: string, en: string) => (lang === 'ru' ? ru : en);
  const tokenKey = `chess_room_token_${code}`;

  const [settings, setSettings] = useState<Settings | null>(null);
  const [room, setRoom] = useState<RoomInfo | null>(null);
  const [game, setGame] = useState<GameState | null>(null);
  const [phase, setPhase] = useState<'loading' | 'lobby' | 'connecting' | 'connected' | 'error'>('loading');
  const [role, setRole] = useState<Role | null>(null);
  const [myName, setMyName] = useState(() => localStorage.getItem('chess_trainer_nickname') || 'Player');
  const [wsConnected, setWsConnected] = useState(false);
  const [syncedAt, setSyncedAt] = useState(Date.now());
  const [flipped, setFlipped] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [modalGameId, setModalGameId] = useState<string | null>(null);
  const [loadingRoom, setLoadingRoom] = useState(true);
  const [qualityMap, setQualityMap] = useState<Record<number, MoveQualityResult>>({});
  const [commentMap, setCommentMap] = useState<Record<number, MoveCommentary>>({});
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [commentError, setCommentError] = useState('');

  const wsRef = useRef<WebSocket | null>(null);
  const tokenRef = useRef<string>('');
  const nameRef = useRef<string>(myName);
  const shouldReconnectRef = useRef(true);
  const reconnectTimerRef = useRef<number | null>(null);
  const prevGameStatusRef = useRef<string | null>(null);
  const prevMoveCountRef = useRef(0);
  const toastTimerRef = useRef<number | null>(null);
  const joinedRoleRef = useRef<Role | null>(null);
  const qualityRef = useRef<Record<number, MoveQualityResult>>({});
  const commentRef = useRef<Record<number, MoveCommentary>>({});

  const commentaryEnabled = settings?.commentary_enabled ?? true;
  const voiceEnabled = settings?.commentary_voice ?? true;
  const {
    speakingKey,
    voiceError,
    clearVoiceError,
    speakNow: speakCommentNow,
    stop: stopSpeech,
  } = useTts(lang);

  useEffect(() => {
    api
      .get<Settings>('/api/settings')
      .then((st) => {
        setSettings(st);
        const storedName = localStorage.getItem('chess_trainer_nickname');
        if (storedName) {
          setMyName(storedName);
          nameRef.current = storedName;
        } else if (st.nickname) {
          setMyName(st.nickname);
          nameRef.current = st.nickname;
          localStorage.setItem('chess_trainer_nickname', st.nickname);
        }
      })
      .catch(() => undefined);
  }, []);

  function showToast(message: string) {
    setToast(message);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(''), 3500);
  }

  useEffect(() => {
    if (!code) {
      setError(tx('Комната не найдена', 'Room not found'));
      setPhase('error');
      setLoadingRoom(false);
      return;
    }
    api
      .get<RoomInfo>(`/api/rooms/${code}`)
      .then((info) => {
        setRoom(info);
        setLoadingRoom(false);
        const savedToken = sessionStorage.getItem(tokenKey);
        if (savedToken) {
          connect(savedToken);
        } else {
          setPhase('lobby');
        }
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : String(err));
        setPhase('error');
        setLoadingRoom(false);
      });
    return () => {
      shouldReconnectRef.current = false;
      if (reconnectTimerRef.current) window.clearTimeout(reconnectTimerRef.current);
      if (wsRef.current) {
        try {
          wsRef.current.close();
        } catch {
          // ignore
        }
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code]);

  function handleMessage(msg: Record<string, unknown>) {
    const type = msg.type;
    if (type === 'joined') {
      const joinedRole = (msg.role as Role) || 'spectator';
      joinedRoleRef.current = joinedRole;
      setRole(joinedRole);
      const token = typeof msg.token === 'string' ? msg.token : '';
      if (token) {
        tokenRef.current = token;
        sessionStorage.setItem(tokenKey, token);
      }
      if (typeof msg.name === 'string' && msg.name) {
        nameRef.current = msg.name;
        setMyName(msg.name);
      }
      setPhase('connected');
      return;
    }
    if (type === 'state') {
      const state = msg as unknown as WsStateMessage;
      setRoom(state.room);
      setSyncedAt(Date.now());
      setPending(false);
      setGame((prevGame) => {
        const next = state.game;
        if (next) {
          if (prevGame && prevGame.id === next.id) {
            if (prevGame.status === 'active' && next.status === 'finished') {
              setModalGameId(next.id);
              setSyncedAt(Date.now());
            }
            if (next.moves_uci.length > prevGame.moves_uci.length && settings?.sound) {
              if (next.in_check) playSound('check');
              else playSound('move');
            }
          } else {
            prevMoveCountRef.current = next.moves_uci.length;
          }
          if (next.status === 'finished' && prevGame?.status !== 'finished') {
            if (settings?.sound) playSound('end');
          }
        }
        return next;
      });
      setError('');
      return;
    }
    if (type === 'error') {
      const message = msg.message;
      let text = '';
      if (message && typeof message === 'object') {
        const m = message as Record<string, string>;
        text = m[lang] || m.ru || m.en || '';
      } else if (typeof message === 'string') {
        text = message;
      }
      if (text) showToast(text);
    }
  }

  function connect(token: string) {
    if (!code) return;
    shouldReconnectRef.current = true;
    setPhase('connecting');
    const url = wsUrl(code, nameRef.current, token, getPlayerId());
    let ws: WebSocket;
    try {
      ws = new WebSocket(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setPhase('error');
      return;
    }
    wsRef.current = ws;
    ws.onopen = () => {
      setWsConnected(true);
      setError('');
    };
    ws.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as Record<string, unknown>;
        handleMessage(parsed);
      } catch {
        // ignore malformed frames
      }
    };
    ws.onerror = () => {
      setWsConnected(false);
    };
    ws.onclose = () => {
      setWsConnected(false);
      if (wsRef.current === ws) wsRef.current = null;
      if (!shouldReconnectRef.current) return;
      if (reconnectTimerRef.current) window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = window.setTimeout(() => {
        if (!shouldReconnectRef.current) return;
        const saved = tokenRef.current || sessionStorage.getItem(tokenKey) || '';
        connect(saved);
      }, 1500);
    };
  }

  function joinAsGuest() {
    const name = (myName || 'Guest').trim() || 'Guest';
    nameRef.current = name;
    localStorage.setItem('chess_trainer_nickname', name);
    tokenRef.current = '';
    connect('');
  }

  function joinAsSpectator() {
    const name = (myName || 'Spectator').trim() || 'Spectator';
    nameRef.current = name;
    tokenRef.current = '';
    connect('');
  }

  function send(payload: Record<string, unknown>) {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      showToast(tx('Нет соединения с сервером', 'Not connected to the server'));
      return false;
    }
    ws.send(JSON.stringify(payload));
    return true;
  }

  const myColor: Side | null = useMemo(() => {
    if (!room || !role) return null;
    if (role === 'host') return room.host_color;
    if (role === 'guest') return room.guest_color;
    return null;
  }, [room, role]);

  const orientation: Side = useMemo(() => {
    let base: Side = 'white';
    if (room && role === 'host') base = room.host_color;
    else if (room && role === 'guest') base = room.guest_color;
    return flipped ? (base === 'white' ? 'black' : 'white') : base;
  }, [room, role, flipped]);

  const activeSideMs = game?.timed && game?.status === 'active'
    ? (game.turn === 'white' ? game.white_ms : game.black_ms)
    : null;
  const activeRemaining = useLiveRemaining(activeSideMs, Boolean(game?.status === 'active' && game?.timed), syncedAt);

  useEffect(() => {
    if (!game || game.status !== 'active' || !game.timed) return;
    if (activeRemaining === null || activeRemaining > 0 || !wsConnected) return;
    const timer = window.setInterval(() => {
      send({ type: 'timeout_check' });
    }, 900);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeRemaining !== null && activeRemaining <= 0, game?.id, game?.status, wsConnected]);

  function handleMove(move: { from: string; to: string; promotion?: string }) {
    if (!game || game.status !== 'active' || !myColor || pending) return;
    if (game.turn !== myColor) return;
    const uci = `${move.from}${move.to}${move.promotion || ''}`;
    if (send({ type: 'move', uci })) {
      setPending(true);
      setSelectedPly(null);
      setCommentError('');
    }
  }

  function resign() {
    if (!window.confirm(tx('Сдаться в партии?', 'Resign the game?'))) return;
    send({ type: 'resign' });
  }

  function offerDraw() {
    send({ type: 'draw_offer' });
  }

  function rematch() {
    send({ type: 'rematch' });
    setModalGameId(null);
  }

  async function copyLink() {
    const link = `${window.location.origin}/room/${code}`;
    try {
      await navigator.clipboard.writeText(link);
    } catch {
      // ignore clipboard errors
    }
    showToast(tx('Ссылка скопирована', 'Link copied'));
  }

  useEffect(() => {
    qualityRef.current = {};
    commentRef.current = {};
    setQualityMap({});
    setCommentMap({});
    setSelectedPly(null);
    setCommentError('');
    stopSpeech();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [game?.id]);

  useEffect(() => {
    if (!game || !myColor || !commentaryEnabled) return;
    const moves = game.move_history;
    const openingName = game.opening ? bi(game.opening.name) : null;
    let lastMyPly = -1;
    for (let k = moves.length - 1; k >= 0; k -= 1) {
      if (moves[k].side === myColor) {
        lastMyPly = k;
        break;
      }
    }
    let cancelled = false;
    (async () => {
      for (let i = 0; i < moves.length; i += 1) {
        const move = moves[i];
        if (move.side !== myColor || !move.fen_before) continue;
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
          qualityRef.current = { ...qualityRef.current, [i]: quality };
          setQualityMap({ ...qualityRef.current });
        }
        if (commentRef.current[i]) continue;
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
          commentRef.current = { ...commentRef.current, [i]: comment };
          setCommentMap({ ...commentRef.current });
          if (i === lastMyPly) {
            setSelectedPly(i);
            setCommentError('');
            if (voiceEnabled) void speakCommentNow(String(i), commentarySpeechText(comment));
          }
        } catch {
          if (!cancelled && i === lastMyPly) setCommentError(t('coach.error'));
          continue;
        }
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [game?.id, game?.moves_uci.length, myColor, commentaryEnabled, voiceEnabled, lang]);

  const latestMyPly = useMemo(() => {
    if (!game || !myColor) return null;
    for (let i = game.move_history.length - 1; i >= 0; i -= 1) {
      if (game.move_history[i].side === myColor) return i;
    }
    return null;
  }, [game, myColor]);

  const displayedPly = selectedPly !== null && game && selectedPly < game.move_history.length ? selectedPly : latestMyPly;
  const displayedComment = displayedPly !== null ? commentMap[displayedPly] || null : null;
  const coachLoading = Boolean(
    game &&
      myColor &&
      commentaryEnabled &&
      displayedPly !== null &&
      game.move_history[displayedPly]?.side === myColor &&
      !displayedComment &&
      !commentError,
  );

  const finished = game?.status === 'finished';
  const gameMoves: MoveDisplayItem[] = useMemo(
    () =>
      game
        ? game.move_history.map((move, index) => {
            const quality = qualityMap[index];
            return {
              san: move.san,
              uci: move.uci,
              category: quality?.classification || null,
              evalText: quality?.eval_after?.text || null,
              cpLoss: quality?.cp_loss,
              accuracy: quality?.accuracy,
            };
          })
        : [],
    [game, qualityMap],
  );

  const drawOfferByMe = Boolean(room && myColor && room.draw_offer_by === myColor);
  const drawOfferByOpponent = Boolean(room && room.draw_offer_by && myColor && room.draw_offer_by !== myColor);
  const rematchVoted = Boolean(room && role && room.rematch_requested.includes(role));

  if (loadingRoom) {
    return <div className="page muted">{t('common.loading')}</div>;
  }
  if (phase === 'error' && !room) {
    return (
      <div className="page">
        <div className="alert alert-error">{error || tx('Комната не найдена', 'Room not found')}</div>
        <button type="button" className="btn" onClick={() => navigate('/play?tab=online')}>
          {t('common.back')}
        </button>
      </div>
    );
  }

  if (phase === 'lobby' && room) {
    const canJoinGuest = !room.guest_name;
    return (
      <div className="page">
        <div className="page-head">
          <div>
            <h1>{t('room.title')}</h1>
            <p className="muted">{t('room.share')}</p>
          </div>
        </div>
        {error && <div className="alert alert-error">{error}</div>}
        <div className="lobby-layout">
          <section className="card lobby-info">
            <div className="room-code-box">
              <span className="muted small">{t('room.code')}</span>
              <strong>{room.code}</strong>
            </div>
            <div className="lobby-rows">
              <div>
                <span className="muted">{t('room.playerWhite')}</span>
                <strong>{room.host_color === 'white' ? room.host_name : room.guest_name || '—'}</strong>
              </div>
              <div>
                <span className="muted">{t('room.playerBlack')}</span>
                <strong>{room.host_color === 'black' ? room.host_name : room.guest_name || '—'}</strong>
              </div>
              <div>
                <span className="muted">{t('play.time')}</span>
                <strong>{room.time_control.label}</strong>
              </div>
            </div>
            <div className="muted small">
              {room.host_name} ({room.host_color === 'white' ? t('play.color.white') : t('play.color.black')})
            </div>
            <button type="button" className="btn" onClick={copyLink}>{t('room.copyLink')}</button>
            {room.status !== 'waiting' && <div className="alert alert-info">{tx('Партия уже идёт — можно подключиться как зритель.', 'The game is already in progress — you can join as a spectator.')}</div>}
            {room.status === 'waiting' && <div className="alert alert-info">{t('room.waitingOpponent')}</div>}
          </section>
          <section className="card lobby-join">
            <h2>{t('room.joinAs')}</h2>
            <label className="field">
              <span>{t('play.name')}</span>
              <input className="input" value={myName} maxLength={40} onChange={(event) => setMyName(event.target.value)} />
            </label>
            {canJoinGuest && room.status === 'waiting' ? (
              <button type="button" className="btn btn-primary" onClick={joinAsGuest}>
                {t('room.joinGame')}
              </button>
            ) : (
              <button type="button" className="btn btn-primary" onClick={joinAsSpectator}>
                {t('room.watch')}
              </button>
            )}
            <button type="button" className="btn btn-ghost" onClick={() => navigate('/play?tab=online')}>
              {t('common.back')}
            </button>
          </section>
        </div>
      </div>
    );
  }

  const perspective = myColor;
  const topSide: Side = orientation === 'white' ? 'black' : 'white';
  const bottomSide: Side = orientation;

  function nameFor(side: Side): string {
    if (!room) return '';
    if (side === 'white') {
      return room.host_color === 'white' ? room.host_name : room.guest_name || tx('Ожидается игрок', 'Waiting for player');
    }
    return room.host_color === 'black' ? room.host_name : room.guest_name || tx('Ожидается игрок', 'Waiting for player');
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('room.title')}</h1>
          <p className="muted">
            {t('room.code')}: <strong>{code}</strong> · {room?.host_color && t('play.time')}: {room?.time_control.label}
            {game?.opening && ` · ${bi(game.opening.name)}`}
          </p>
        </div>
        <div className="page-head-actions">
          <span className={`connection-pill ${wsConnected ? 'online' : 'offline'}`}>
            <span className={`dot ${wsConnected ? 'dot-green' : 'dot-red'}`} />
            {wsConnected ? t('room.connected') : t('room.disconnected')}
          </span>
          <button type="button" className="btn btn-sm" onClick={copyLink}>{t('room.copyLink')}</button>
          <button type="button" className="btn btn-sm" onClick={() => setFlipped((f) => !f)}>{t('common.flip')}</button>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => navigate('/play?tab=online')}>{t('room.leave')}</button>
        </div>
      </div>
      {toast && <div className="toast">{toast}</div>}
      {phase === 'connecting' && <div className="alert alert-info">{t('room.connecting')}</div>}
      {!wsConnected && phase !== 'connecting' && <div className="alert alert-warning">{t('room.disconnected')}</div>}

      <div className="game-layout">
        <div className="game-board-col game-board-full">
          <div className="game-board-area">
            {game && room ? (
              <>
                <div className="player-row">
                  <div className="player-info">
                    <span className="avatar">{nameFor(topSide).slice(0, 1).toUpperCase()}</span>
                    <div>
                      <strong>{nameFor(topSide)}</strong>
                      <div className="muted small">
                        {topSide === 'white' ? t('play.color.white') : t('play.color.black')}
                        {room.players_connected[topSide] ? ' · ●' : ' · ○'}
                      </div>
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
                    interactive={Boolean(wsConnected && game.status === 'active' && myColor && game.turn === myColor && !pending)}
                    legalMoves={game.legal_moves}
                    onMove={handleMove}
                    arrows={[]}
                    showCoordinates={settings?.coordinates ?? true}
                    legalHighlight={settings?.legal_moves ?? true}
                    autoPromote={settings?.auto_promote ?? false}
                  />
                </div>

                <div className="player-row">
                  <div className="player-info">
                    <span className="avatar">{nameFor(bottomSide).slice(0, 1).toUpperCase()}</span>
                    <div>
                      <strong>{nameFor(bottomSide)}</strong>
                      <div className="muted small">
                        {bottomSide === 'white' ? t('play.color.white') : t('play.color.black')}
                        {room.players_connected[bottomSide] ? ' · ●' : ' · ○'}
                        {myColor === bottomSide && ` · ${t('room.youPlay')}`}
                      </div>
                    </div>
                  </div>
                  <Clock
                    ms={bottomSide === 'white' ? game.white_ms : game.black_ms}
                    active={game.status === 'active' && game.turn === bottomSide}
                    syncedAt={syncedAt}
                    timed={game.timed}
                  />
                </div>
              </>
            ) : (
              <div className="card lobby-waiting">
                <div className="complete-icon">♞</div>
                <h2>{t('room.waiting')}</h2>
                <p className="muted">{t('room.share')}</p>
                <div className="room-code-box">
                  <span className="muted small">{t('room.code')}</span>
                  <strong>{room?.code || code}</strong>
                </div>
                <button type="button" className="btn btn-primary" onClick={copyLink}>{t('room.copyLink')}</button>
              </div>
            )}
          </div>
        </div>

        <aside className="game-panel">
          <div className="card game-status-card">
            <div className="status-line">
              <span className={`status-dot ${game?.status === 'active' ? 'dot-green' : 'dot-gray'}`} />
              <strong>
                {finished
                  ? resultText(game?.result || null, lang)
                  : game?.status === 'active'
                    ? game.turn === myColor
                      ? t('play.yourTurn')
                      : myColor
                        ? t('play.opponentTurn')
                        : t('room.spectator')
                    : t('room.waiting')}
              </strong>
              {myColor && <span className="badge">{myColor === 'white' ? t('play.color.white') : t('play.color.black')}</span>}
            </div>
            {role === 'spectator' && <div className="muted small">{t('room.spectator')}</div>}
            {finished && (
              <div className="result-line">
                <button type="button" className="btn btn-sm btn-primary" onClick={() => game && navigate(`/analysis/${game.id}`)}>
                  {t('play.review')}
                </button>
                {role !== 'spectator' && (
                  <button type="button" className="btn btn-sm" onClick={rematch} disabled={rematchVoted}>
                    {rematchVoted ? t('room.rematchWaiting') : t('room.rematch')}
                  </button>
                )}
              </div>
            )}
            {!finished && room?.rematch_requested.length ? (
              <div className="muted small">{t('room.rematchWaiting')}</div>
            ) : null}
            {drawOfferByOpponent && !finished && (
              <div className="alert alert-info draw-offer">
                <div>{t('room.opponentOfferedDraw')}</div>
                <div className="controls-row">
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => send({ type: 'draw_accept' })}>
                    {t('room.accept')}
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => send({ type: 'draw_decline' })}>
                    {t('room.decline')}
                  </button>
                </div>
              </div>
            )}
            {drawOfferByMe && !finished && <div className="alert alert-info">{t('play.drawOffered')}</div>}
          </div>

          {myColor && commentaryEnabled && (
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
              hint={displayedPly === null ? t('coach.noMove') : undefined}
            />
          )}

          <div className="card">
            <div className="card-head">
              <div className="panel-subtitle">{t('play.moves')}</div>
            </div>
            <MoveList
              moves={gameMoves}
              currentIndex={displayedPly}
              onSelect={(ply) => {
                setSelectedPly(ply);
                setCommentError('');
                clearVoiceError();
              }}
              emptyText={t('play.noMoves')}
            />
            <div className="muted small room-eval-note">
              {t('room.liveCoachNote')}
            </div>
          </div>

          {game?.status === 'active' && (
            <div className="card controls-card">
              <div className="controls-row">
                {myColor && (
                  <>
                    <button type="button" className="btn btn-sm" onClick={offerDraw} disabled={Boolean(room?.draw_offer_by)}>
                      {t('play.offerDraw')}
                    </button>
                    {game.claimable_draw && (
                      <button type="button" className="btn btn-sm" onClick={() => send({ type: 'claim_draw' })}>
                        {t('play.claimDraw')}
                      </button>
                    )}
                    <button type="button" className="btn btn-sm btn-danger-ghost" onClick={resign}>
                      {t('play.resign')}
                    </button>
                  </>
                )}
              </div>
            </div>
          )}
        </aside>
      </div>

      {game && modalGameId === game.id && (
        <GameOverModal
          game={game}
          perspective={perspective}
          onClose={() => setModalGameId(null)}
          onReview={() => navigate(`/analysis/${game.id}`)}
          onRematch={role !== 'spectator' ? rematch : undefined}
        />
      )}
    </div>
  );
}
