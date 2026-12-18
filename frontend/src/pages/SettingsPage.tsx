import { useEffect, useState } from 'react';
import { api, ApiError } from '../api';
import { useI18n } from '../i18n';
import { speakText, TtsError } from '../tts';
import type { CoachTestResult, EngineEvalResponse, EngineStatus, Settings, TtsStatus } from '../types';

export default function SettingsPage() {
  const { t, setLang } = useI18n();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [status, setStatus] = useState<EngineStatus | null>(null);
  const [ttsStatus, setTtsStatus] = useState<TtsStatus | null>(null);
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState('');
  const [testingDeepseek, setTestingDeepseek] = useState(false);
  const [deepseekResult, setDeepseekResult] = useState('');
  const [testingVoice, setTestingVoice] = useState(false);
  const [voiceTestResult, setVoiceTestResult] = useState('');
  const [resetting, setResetting] = useState(false);

  async function load() {
    try {
      const [s, st, tts] = await Promise.all([
        api.get<Settings>('/api/settings'),
        api.get<EngineStatus>('/api/engine/status'),
        api.get<TtsStatus>('/api/tts/status').catch(() => null),
      ]);
      setSettings(s);
      setStatus(st);
      setTtsStatus(tts);
      setApiKeyInput('');
      if (s.board_theme) document.documentElement.dataset.boardTheme = s.board_theme;
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  useEffect(() => {
    load();
  }, []);

  function update<K extends keyof Settings>(key: K, value: Settings[K]) {
    setSettings((prev) => (prev ? { ...prev, [key]: value } : prev));
    setSaved(false);
  }

  async function save() {
    if (!settings) return;
    try {
      const payload: Settings = { ...settings };
      if (apiKeyInput.trim()) payload.deepseek_api_key = apiKeyInput.trim();
      else delete payload.deepseek_api_key;
      const updated = await api.put<Settings>('/api/settings', payload);
      setSettings(updated);
      setApiKeyInput('');
      localStorage.setItem('chess_trainer_nickname', updated.nickname);
      document.documentElement.dataset.boardTheme = updated.board_theme;
      setLang(updated.language);
      setSaved(true);
      const st = await api.get<EngineStatus>('/api/engine/status');
      setStatus(st);
      setError('');
      window.setTimeout(() => setSaved(false), 2500);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  }

  async function testEngine() {
    setTesting(true);
    setTestResult('');
    try {
      const result = await api.post<EngineEvalResponse>('/api/engine/eval', {
        fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1',
        depth: 8,
        movetime_ms: 200,
        multipv: 1,
      });
      setTestResult(`${result.engine_name} · ${result.eval.text} · depth ${result.depth}`);
      const st = await api.get<EngineStatus>('/api/engine/status');
      setStatus(st);
    } catch (err) {
      setTestResult(err instanceof Error ? err.message : String(err));
    } finally {
      setTesting(false);
    }
  }

  async function testDeepseek() {
    setTestingDeepseek(true);
    setDeepseekResult('');
    try {
      const payload = apiKeyInput.trim() ? { api_key: apiKeyInput.trim() } : {};
      const result = await api.post<CoachTestResult>('/api/coach/test', payload);
      if (result.ok) {
        setDeepseekResult(t('settings.deepseekOk', { model: result.model || 'deepseek-chat' }));
      } else {
        setDeepseekResult(t('settings.deepseekError', { error: result.error || result.code }));
      }
    } catch (err) {
      setDeepseekResult(t('settings.deepseekError', { error: err instanceof Error ? err.message : String(err) }));
    } finally {
      setTestingDeepseek(false);
    }
  }

  async function refreshTts() {
    try {
      const tts = await api.get<TtsStatus>('/api/tts/status');
      setTtsStatus(tts);
    } catch (err) {
      setTtsStatus({
        available: false,
        url: '',
        service: 'chess-tts',
        engine: 'edge-tts',
        error: err instanceof Error ? err.message : String(err),
      });
    }
  }

  async function testVoice() {
    setTestingVoice(true);
    setVoiceTestResult('');
    const voiceLang = settings?.language === 'en' ? 'en' : 'ru';
    const sample = voiceLang === 'en' ? 'Voice check is working.' : 'Проверка озвучки работает.';
    try {
      await speakText(sample, voiceLang);
      setVoiceTestResult(t('settings.voiceOk'));
      await refreshTts();
    } catch (err) {
      const message = err instanceof TtsError && err.code === 'autoplay_blocked'
        ? t('coach.autoplayBlocked')
        : err instanceof Error
          ? err.message
          : String(err);
      setVoiceTestResult(t('settings.voiceError', { error: message }));
      await refreshTts();
    } finally {
      setTestingVoice(false);
    }
  }

  async function clearDeepseekKey() {
    if (!window.confirm(t('settings.deepseekClearConfirm'))) return;
    try {
      const updated = await api.put<Settings>('/api/settings', { deepseek_api_key_clear: true });
      setSettings(updated);
      setApiKeyInput('');
      setDeepseekResult('');
      setError('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  }

  async function resetProgress() {
    if (!window.confirm(t('settings.resetConfirm'))) return;
    setResetting(true);
    try {
      await api.post('/api/settings/reset-progress');
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setResetting(false);
    }
  }

  if (!settings) {
    return (
      <div className="page">
        {error ? <div className="alert alert-error">{error}</div> : <div className="muted">{t('common.loading')}</div>}
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('settings.title')}</h1>
        </div>
        <button type="button" className="btn btn-primary" onClick={save}>
          {t('common.save')}
        </button>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {saved && <div className="alert alert-success">{t('settings.saved')}</div>}

      <div className="settings-grid">
        <section className="card">
          <h2>{t('settings.profile')}</h2>
          <label className="field">
            <span>{t('settings.nickname')}</span>
            <input
              className="input"
              value={settings.nickname}
              maxLength={40}
              onChange={(event) => update('nickname', event.target.value)}
            />
          </label>
          <label className="field">
            <span>{t('settings.language')}</span>
            <select
              className="input"
              value={settings.language}
              onChange={(event) => update('language', event.target.value as Settings['language'])}
            >
              <option value="ru">Русский</option>
              <option value="en">English</option>
            </select>
          </label>
        </section>

        <section className="card">
          <h2>{t('settings.board')}</h2>
          <label className="field">
            <span>{t('settings.theme')}</span>
            <select
              className="input"
              value={settings.board_theme}
              onChange={(event) => update('board_theme', event.target.value as Settings['board_theme'])}
            >
              <option value="green">{t('settings.theme.green')}</option>
              <option value="brown">{t('settings.theme.brown')}</option>
              <option value="blue">{t('settings.theme.blue')}</option>
              <option value="slate">{t('settings.theme.slate')}</option>
            </select>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={settings.sound}
              onChange={(event) => update('sound', event.target.checked)}
            />
            <span>{t('settings.sound')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={settings.coordinates}
              onChange={(event) => update('coordinates', event.target.checked)}
            />
            <span>{t('settings.coordinates')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={settings.legal_moves}
              onChange={(event) => update('legal_moves', event.target.checked)}
            />
            <span>{t('settings.legalMoves')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={settings.auto_promote}
              onChange={(event) => update('auto_promote', event.target.checked)}
            />
            <span>{t('settings.autoPromote')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={settings.show_live_eval}
              onChange={(event) => update('show_live_eval', event.target.checked)}
            />
            <span>{t('settings.showLiveEval')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={settings.show_best_move_arrow}
              onChange={(event) => update('show_best_move_arrow', event.target.checked)}
            />
            <span>{t('settings.showBestMoveArrow')}</span>
          </label>
          <label className="field">
            <span>{t('settings.animation')}: {settings.animation_ms}</span>
            <input
              type="range"
              min={0}
              max={600}
              step={20}
              value={settings.animation_ms}
              onChange={(event) => update('animation_ms', Number(event.target.value))}
            />
          </label>
        </section>

        <section className="card settings-engine">
          <h2>{t('settings.engine')}</h2>
          <div className={`engine-status ${status?.kind === 'stockfish' ? 'engine-ok' : 'engine-fallback'}`}>
            <div className="engine-status-title">{t('settings.engineStatus')}</div>
            <div>
              <strong>{status?.name || '—'}</strong>
            </div>
            {status?.path && <div className="muted mono">{status.path}</div>}
            {status?.kind !== 'stockfish' && (
              <div className="alert alert-warning">{status?.error || t('settings.engineFallback')}</div>
            )}
            <button type="button" className="btn btn-sm" onClick={testEngine} disabled={testing}>
              {testing ? t('common.loading') : t('settings.testEngine')}
            </button>
            {testResult && <div className="test-result">{testResult}</div>}
          </div>
          <label className="field">
            <span>{t('settings.stockfishPath')}</span>
            <input
              className="input mono"
              value={settings.stockfish_path}
              placeholder="C:\\dev\\chess\\tools\\stockfish\\stockfish.exe"
              onChange={(event) => update('stockfish_path', event.target.value)}
            />
          </label>
          <label className="field">
            <span>{t('settings.engineDepth')}: {settings.engine_depth}</span>
            <input
              type="range"
              min={1}
              max={24}
              value={settings.engine_depth}
              onChange={(event) => update('engine_depth', Number(event.target.value))}
            />
          </label>
          <label className="field">
            <span>{t('settings.engineMovetime')}: {settings.engine_movetime_ms}</span>
            <input
              type="range"
              min={50}
              max={3000}
              step={50}
              value={settings.engine_movetime_ms}
              onChange={(event) => update('engine_movetime_ms', Number(event.target.value))}
            />
          </label>
        </section>

        <section className="card settings-coach">
          <h2>{t('settings.coach')}</h2>
          <label className="field">
            <span>{t('settings.deepseekKey')}</span>
            <input
              className="input mono"
              type="password"
              autoComplete="off"
              value={apiKeyInput}
              placeholder={settings.deepseek_api_key_set ? t('settings.deepseekKeySaved') : t('settings.deepseekKeyPlaceholder')}
              onChange={(event) => {
                setApiKeyInput(event.target.value);
                setSaved(false);
                setDeepseekResult('');
              }}
            />
            <span className="muted small">{t('settings.deepseekKeyHint')}</span>
          </label>
          <div className="controls-row">
            <button
              type="button"
              className="btn btn-sm"
              onClick={testDeepseek}
              disabled={testingDeepseek || (!apiKeyInput.trim() && !settings.deepseek_api_key_set)}
            >
              {testingDeepseek ? t('common.loading') : t('settings.deepseekTest')}
            </button>
            {settings.deepseek_api_key_set && (
              <button type="button" className="btn btn-sm btn-ghost" onClick={clearDeepseekKey}>
                {t('settings.deepseekClear')}
              </button>
            )}
          </div>
          {deepseekResult && <div className="test-result">{deepseekResult}</div>}
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={settings.commentary_enabled}
              onChange={(event) => update('commentary_enabled', event.target.checked)}
            />
            <span>{t('settings.commentaryEnabled')}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={settings.commentary_voice}
              onChange={(event) => update('commentary_voice', event.target.checked)}
            />
            <span>{t('settings.commentaryVoice')}</span>
          </label>
          <div className="tts-status small">
            <span className="muted">{t('settings.ttsStatus')}: </span>
            <span className={`badge ${ttsStatus?.available ? 'badge-success' : 'badge-danger'}`}>
              {ttsStatus?.available ? t('settings.ttsAvailable') : t('settings.ttsUnavailable')}
            </span>
            {ttsStatus?.url && <span className="muted mono"> {ttsStatus.url}</span>}
          </div>
          {ttsStatus && !ttsStatus.available && ttsStatus.error && (
            <div className="muted small mono">{ttsStatus.error}</div>
          )}
          {ttsStatus && !ttsStatus.available && (
            <div className="muted small">{t('settings.ttsDockerHint')}</div>
          )}
          <div className="controls-row">
            <button type="button" className="btn btn-sm" onClick={refreshTts}>
              {t('settings.ttsRefresh')}
            </button>
            <button type="button" className="btn btn-sm" onClick={testVoice} disabled={testingVoice}>
              {testingVoice ? t('common.loading') : t('settings.testVoice')}
            </button>
          </div>
          {voiceTestResult && <div className="test-result">{voiceTestResult}</div>}
        </section>

        <section className="card">
          <h2>{t('settings.danger')}</h2>
          <p className="muted">{t('settings.resetConfirm')}</p>
          <button type="button" className="btn btn-danger" onClick={resetProgress} disabled={resetting}>
            {t('settings.resetProgress')}
          </button>
        </section>
      </div>
    </div>
  );
}
