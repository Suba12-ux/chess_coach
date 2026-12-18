export class TtsError extends Error {
  code: 'autoplay_blocked' | 'failed';

  constructor(message: string, code: 'autoplay_blocked' | 'failed' = 'failed') {
    super(message);
    this.name = 'TtsError';
    this.code = code;
  }
}

let currentAudio: HTMLAudioElement | null = null;
let currentUrl: string | null = null;
let currentAbort: AbortController | null = null;
let requestSeq = 0;
let stopResolver: (() => void) | null = null;

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function abortPending(): void {
  if (currentAbort) {
    try {
      currentAbort.abort();
    } catch {
      // ignore abort errors
    }
    currentAbort = null;
  }
}

function releaseAudio(): void {
  if (currentAudio) {
    currentAudio.onended = null;
    currentAudio.onerror = null;
    try {
      currentAudio.pause();
    } catch {
      // ignore playback errors while stopping
    }
    currentAudio = null;
  }
  if (currentUrl) {
    URL.revokeObjectURL(currentUrl);
    currentUrl = null;
  }
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore speech synthesis errors while stopping
    }
  }
  const resolve = stopResolver;
  stopResolver = null;
  if (resolve) resolve();
}

function browserSpeechSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.speechSynthesis !== 'undefined' &&
    typeof SpeechSynthesisUtterance !== 'undefined'
  );
}

function hasBrowserVoice(language: 'ru' | 'en'): boolean {
  if (!browserSpeechSupported()) return false;
  const prefix = language === 'en' ? 'en' : 'ru';
  try {
    return window.speechSynthesis.getVoices().some((item) => item.lang.toLowerCase().startsWith(prefix));
  } catch {
    return false;
  }
}

function speakWithBrowser(text: string, language: 'ru' | 'en', seq: number): Promise<boolean> {
  if (!browserSpeechSupported()) return Promise.resolve(false);
  const synth = window.speechSynthesis;
  const voices = synth.getVoices();
  const prefix = language === 'en' ? 'en' : 'ru';
  const voice = voices.find((item) => item.lang.toLowerCase().startsWith(prefix));
  if (voices.length > 0 && !voice) return Promise.resolve(false);
  try {
    synth.cancel();
  } catch {
    // ignore cancel errors before speaking
  }
  return new Promise<boolean>((resolve) => {
    let finished = false;
    let startTimer: ReturnType<typeof setTimeout> | undefined;
    const finish = (ok: boolean) => {
      if (finished) return;
      finished = true;
      if (startTimer !== undefined) clearTimeout(startTimer);
      if (stopResolver === onStop) stopResolver = null;
      resolve(ok);
    };
    const onStop = () => finish(true);
    stopResolver = onStop;
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = language === 'en' ? 'en-US' : 'ru-RU';
    utterance.rate = 1.35;
    if (voice) utterance.voice = voice;
    utterance.onstart = () => {
      if (startTimer !== undefined) clearTimeout(startTimer);
    };
    utterance.onend = () => finish(true);
    utterance.onerror = () => finish(false);
    startTimer = setTimeout(() => {
      if (!finished) {
        try {
          synth.cancel();
        } catch {
          // ignore cancel errors
        }
        finish(false);
      }
    }, 5000);
    if (seq !== requestSeq) {
      finish(false);
      return;
    }
    try {
      synth.speak(utterance);
    } catch {
      finish(false);
    }
  });
}

export function stopSpeaking(): void {
  requestSeq += 1;
  abortPending();
  releaseAudio();
}

export function isSpeaking(): boolean {
  return Boolean(currentAudio && !currentAudio.paused && !currentAudio.ended);
}

async function requestAudio(
  seq: number,
  body: string,
  signal: AbortSignal,
  browserFallbackAvailable: boolean,
): Promise<Response | null> {
  const maxAttempts = 3;
  const perAttemptTimeoutMs = browserFallbackAvailable ? 6000 : 25000;
  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    const attemptStart = Date.now();
    const attemptController = new AbortController();
    let timedOut = false;
    const onOuterAbort = () => attemptController.abort();
    if (signal.aborted) attemptController.abort();
    else signal.addEventListener('abort', onOuterAbort, { once: true });
    const timer = setTimeout(() => {
      timedOut = true;
      attemptController.abort();
    }, perAttemptTimeoutMs);
    let response: Response;
    try {
      response = await fetch('/api/tts/speak', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body,
        signal: attemptController.signal,
      });
    } catch (err) {
      if (seq !== requestSeq || signal.aborted) return null;
      if (!timedOut && attempt < maxAttempts - 1 && Date.now() - attemptStart < 12000) {
        await delay(1200 * (attempt + 1));
        if (seq !== requestSeq || signal.aborted) return null;
        continue;
      }
      throw new TtsError(timedOut ? 'Сервис озвучки не ответил вовремя' : err instanceof Error ? err.message : String(err));
    } finally {
      clearTimeout(timer);
      signal.removeEventListener('abort', onOuterAbort);
    }
    if (response.ok) return response;
    let message = `HTTP ${response.status}`;
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (typeof data?.detail === 'string') message = data.detail;
    } catch {
      // ignore non-JSON error bodies
    }
    if (
      (response.status === 503 || response.status === 502) &&
      attempt < maxAttempts - 1 &&
      Date.now() - attemptStart < 12000
    ) {
      await delay(1500 * (attempt + 1));
      if (seq !== requestSeq || signal.aborted) return null;
      continue;
    }
    throw new TtsError(message);
  }
  return null;
}

export async function speakText(text: string, language: 'ru' | 'en' = 'ru'): Promise<void> {
  const trimmed = text.trim();
  if (!trimmed) return;
  const seq = ++requestSeq;
  abortPending();
  releaseAudio();
  const controller = new AbortController();
  currentAbort = controller;
  const browserFallbackAvailable = hasBrowserVoice(language);
  try {
    const response = await requestAudio(
      seq,
      JSON.stringify({ text: trimmed.slice(0, 2000), language }),
      controller.signal,
      browserFallbackAvailable,
    );
    if (!response || seq !== requestSeq) return;
    const blob = await response.blob();
    if (seq !== requestSeq) return;
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    currentAudio = audio;
    currentUrl = url;
    await new Promise<void>((resolve, reject) => {
      stopResolver = resolve;
      audio.onended = () => {
        if (currentAudio === audio) releaseAudio();
      };
      audio.onerror = () => {
        stopResolver = null;
        if (currentAudio === audio) releaseAudio();
        reject(new TtsError('audio playback failed'));
      };
      audio.play().catch((err: unknown) => {
        stopResolver = null;
        if (currentAudio === audio) releaseAudio();
        const name = err && typeof err === 'object' && 'name' in err ? String((err as { name?: unknown }).name) : '';
        if (name === 'NotAllowedError') {
          reject(new TtsError('autoplay_blocked', 'autoplay_blocked'));
        } else {
          reject(new TtsError(err instanceof Error ? err.message : String(err)));
        }
      });
    });
  } catch (err) {
    if (seq !== requestSeq) return;
    const error = err instanceof TtsError ? err : new TtsError(err instanceof Error ? err.message : String(err));
    if (error.code !== 'autoplay_blocked') {
      const spoken = await speakWithBrowser(trimmed.slice(0, 2000), language, seq);
      if (spoken) return;
    }
    throw error;
  } finally {
    if (currentAbort === controller) currentAbort = null;
  }
}

export interface SpeechItem {
  key: string;
  text: string;
  language: 'ru' | 'en';
}

export interface SpeechQueueHandlers {
  onSpeaking?: (key: string | null) => void;
  onError?: (key: string, error: TtsError) => void;
}

export function createSpeechQueue(speakFn: (text: string, language: 'ru' | 'en') => Promise<void> = speakText) {
  let items: SpeechItem[] = [];
  let running = false;
  let generation = 0;
  let handlers: SpeechQueueHandlers = {};

  async function process(): Promise<void> {
    if (running) return;
    running = true;
    const myGeneration = generation;
    try {
      while (items.length > 0 && myGeneration === generation) {
        const item = items.shift();
        if (!item) break;
        handlers.onSpeaking?.(item.key);
        try {
          await speakFn(item.text, item.language);
        } catch (err) {
          if (myGeneration !== generation) break;
          const error = err instanceof TtsError
            ? err
            : new TtsError(err instanceof Error ? err.message : String(err));
          handlers.onError?.(item.key, error);
        }
      }
    } finally {
      if (myGeneration === generation) {
        running = false;
        handlers.onSpeaking?.(null);
      }
    }
  }

  return {
    enqueue(item: SpeechItem) {
      items.push(item);
      void process();
    },
    replace(item: SpeechItem) {
      generation += 1;
      items = [item];
      running = false;
      stopSpeaking();
      handlers.onSpeaking?.(null);
      void process();
    },
    clear() {
      generation += 1;
      items = [];
      running = false;
      stopSpeaking();
      handlers.onSpeaking?.(null);
    },
    setHandlers(next: SpeechQueueHandlers) {
      handlers = next;
    },
    pendingCount() {
      return items.length;
    },
  };
}
