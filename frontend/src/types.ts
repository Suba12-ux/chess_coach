export type Side = 'white' | 'black';
export type Lang = 'ru' | 'en';

export interface Bilingual {
  ru: string;
  en: string;
}

export interface EvalInfo {
  score_cp: number | null;
  mate: number | null;
  white_win_pct: number;
  text: string;
  raw_cp?: number;
}

export interface EngineLine {
  move_uci: string;
  move_san: string;
  score_cp: number | null;
  mate: number | null;
  pv_uci: string[];
  pv_san: string[];
  depth?: number | null;
  eval?: EvalInfo;
  eval_text?: string;
}

export interface EngineEvalResponse {
  fen: string;
  engine: string;
  engine_name: string;
  depth: number;
  lines: EngineLine[];
  best_move: EngineLine | null;
  eval: EvalInfo;
  eval_text: string;
  cached?: boolean;
  error?: string | null;
}

export type MoveCategory =
  | 'best'
  | 'excellent'
  | 'good'
  | 'inaccuracy'
  | 'mistake'
  | 'blunder';

export interface MoveQualityResult {
  classification: MoveCategory;
  cp_loss: number;
  win_loss: number;
  accuracy: number;
  is_best: boolean;
  best_move_uci: string | null;
  best_move_san: string | null;
  eval_before: EvalInfo;
  eval_after: EvalInfo;
  fen_before?: string;
  fen_after?: string;
  uci?: string;
  san?: string;
  engine?: string;
  engine_name?: string;
  best_line?: EngineLine | null;
}

export interface MoveHistoryItem {
  ply: number;
  move_number: number;
  side: Side;
  san: string;
  uci: string;
  from: string;
  to: string;
  promotion: string | null;
  fen_before?: string;
  fen_after?: string;
}

export interface EndgameState {
  id: string;
  title: Bilingual;
  goal: 'checkmate' | 'promote' | 'win' | 'draw';
  player_color: Side;
  max_moves: number;
  player_moves: number;
  status: 'ongoing' | 'success' | 'failed';
  reason: string | null;
  hint?: Bilingual;
}

export interface GameState {
  id: string;
  mode: 'bot' | 'local' | 'online' | 'endgame' | 'import';
  status: 'active' | 'finished';
  result: string | null;
  result_reason: string | null;
  white_name: string;
  black_name: string;
  white_id: string | null;
  black_id: string | null;
  local_side: Side | null;
  bot_color: Side | null;
  bot_level: number | null;
  start_fen: string;
  fen: string;
  turn: Side;
  in_check: boolean;
  legal_moves: string[];
  last_move: MoveHistoryItem | null;
  move_history: MoveHistoryItem[];
  moves_uci: string[];
  moves_san: string[];
  pgn: string;
  claimable_draw: string | null;
  time_control: { initial_ms: number | null; increment_ms: number; label: string };
  timed: boolean;
  white_ms: number | null;
  black_ms: number | null;
  increment_ms: number;
  server_time: number;
  opening: { id: string; name: Bilingual | string; eco: string } | null;
  accuracy_white: number | null;
  accuracy_black: number | null;
  review: ReviewResult | null;
  endgame: EndgameState | null;
  created_at: string;
  updated_at: string;
  draw_offer_result?: 'accepted' | 'declined';
}

export interface ReviewMove extends MoveQualityResult {
  ply: number;
  move_number: number;
  side: Side;
  san: string;
  uci: string;
  from: string;
  to: string;
  promotion: string | null;
  fen_before: string;
  fen_after: string;
  best_line?: EngineLine | null;
}

export interface ClassificationCounts {
  best: number;
  excellent: number;
  good: number;
  inaccuracy: number;
  mistake: number;
  blunder: number;
}

export interface ReviewResult {
  start_fen: string;
  moves_uci: string[];
  moves_san: string[];
  result: string | null;
  opening: { id: string; name: Bilingual; eco: string; matched_plies: number } | null;
  moves: ReviewMove[];
  summary: {
    accuracy_white: number | null;
    accuracy_black: number | null;
    counts: { white: ClassificationCounts; black: ClassificationCounts };
    total_moves: number;
    blunders_white: number;
    blunders_black: number;
  };
  eval_graph: { index: number; san?: string; eval: EvalInfo }[];
  engine: string;
  engine_name: string;
  depth: number;
  movetime_ms: number;
  created_at: string;
}

export interface ReviewJob {
  id: string;
  status: 'queued' | 'running' | 'done' | 'error';
  progress: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  result: ReviewResult | null;
  game_id: string | null;
}

export interface Settings {
  nickname: string;
  language: Lang;
  board_theme: 'green' | 'brown' | 'blue' | 'slate';
  sound: boolean;
  coordinates: boolean;
  legal_moves: boolean;
  auto_promote: boolean;
  animation_ms: number;
  engine_depth: number;
  engine_movetime_ms: number;
  stockfish_path: string;
  show_live_eval: boolean;
  deepseek_api_key?: string;
  deepseek_api_key_set?: boolean;
  commentary_enabled: boolean;
  commentary_voice: boolean;
  show_best_move_arrow: boolean;
}

export interface MoveCommentary {
  ply: number;
  san: string;
  uci: string;
  strength: string;
  prospects: string;
  key_idea: string;
  source: 'deepseek' | 'local' | string;
  model?: string | null;
  cached?: boolean;
  warning?: string | null;
}

export interface CoachTestResult {
  ok: boolean;
  code: string;
  error: string | null;
  model: string | null;
  reply?: string;
}

export interface TtsStatus {
  available: boolean;
  url: string;
  service: string;
  engine: string;
  error: string | null;
}

export interface EngineStatus {
  kind: 'stockfish' | 'builtin';
  stockfish_available: boolean;
  name: string;
  path: string | null;
  error: string | null;
  depth: number;
  movetime_ms: number;
  settings?: Settings;
}

export interface PuzzleSummary {
  id: string;
  title: Bilingual;
  fen: string;
  themes: string[];
  difficulty: number;
  rating: number;
  description: Bilingual;
  hint?: Bilingual;
  progress?: { solved: boolean; attempts: number; hints: number; best_ms: number | null };
  state?: PuzzleState;
  daily_date?: string;
}

export interface PuzzleState {
  rating: number;
  streak: number;
  best_streak: number;
  solved_count: number;
  solved_total: number;
  total: number;
}

export interface PuzzleMoveResponse {
  correct: boolean;
  uci: string;
  san: string;
  player_move?: { uci: string; san: string; from: string; to: string; promotion: string | null };
  opponent_move?: { uci: string; san: string; from: string; to: string; promotion: string | null } | null;
  fen: string;
  next_ply: number | null;
  solved: boolean;
  status?: string;
  message: Bilingual;
  progress: { solved: boolean; attempts: number; hints: number; best_ms: number | null };
  state: PuzzleState;
}

export interface LessonStep {
  kind: 'read' | 'move' | 'quiz';
  text: Bilingual;
  fen?: string;
  uci?: string;
  hint?: Bilingual;
  success?: Bilingual;
  options?: { id: string; text: Bilingual }[];
  correct?: string;
  explanation?: Bilingual;
}

export interface LessonSummary {
  id: string;
  chapter_id: string;
  title: Bilingual;
  description: Bilingual;
  step_count: number;
  progress: { step: number; completed: boolean };
}

export interface LessonChapter {
  id: string;
  title: Bilingual;
  description: Bilingual;
  lessons: LessonSummary[];
}

export interface Lesson extends Omit<LessonSummary, 'chapter_id'> {
  chapter_id: string;
  chapter_title: Bilingual;
  steps: LessonStep[];
}

export interface Opening {
  id: string;
  name: Bilingual;
  eco: string;
  moves: string[];
  description: Bilingual;
  ideas: { ru: string[]; en: string[] };
  traps: Bilingual;
  progress: { completed: boolean; best_score: number };
  line_length?: number;
}

export interface EndgameDrill {
  id: string;
  title: Bilingual;
  description: Bilingual;
  fen: string;
  player_color: Side;
  goal: 'checkmate' | 'promote' | 'win' | 'draw';
  max_moves: number;
  hint: Bilingual;
  stats: { attempts: number; successes: number; last_outcome: string | null; last_moves: number | null };
}

export interface RoomInfo {
  code: string;
  status: 'waiting' | 'playing' | 'finished';
  host_name: string;
  guest_name: string | null;
  host_color: Side;
  guest_color: Side;
  time_control: { initial_ms: number | null; increment_ms: number; label: string };
  game_id: string | null;
  draw_offer_by: Side | null;
  rematch_requested: string[];
  players_connected: Record<Side, boolean>;
  created_at: string;
}

export interface RoomCreateResponse {
  code: string;
  host_token: string;
  host_color: Side;
  guest_color: Side;
  room: RoomInfo;
}

export interface StatsResponse {
  total_games: number;
  finished_games: number;
  wins: number;
  losses: number;
  draws: number;
  accuracy_avg: number | null;
  puzzles: PuzzleState;
  lessons: { completed: number; total: number };
  openings: { completed: number; total: number };
  endgames: { successes: number; attempts: number; total: number };
  recent_games: {
    id: string;
    mode: string;
    white_name: string;
    black_name: string;
    result: string | null;
    result_reason: string | null;
    status: string;
    created_at: string;
    time_control: { label: string };
    opening_name: Bilingual | string | null;
    accuracy_white: number | null;
    accuracy_black: number | null;
  }[];
}
