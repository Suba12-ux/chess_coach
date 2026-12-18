import { useEffect, useRef, useState } from 'react';
import { createSpeechQueue } from './tts';

export function useLiveRemaining(ms: number | null, active: boolean, syncedAt: number): number | null {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active || ms === null) return;
    setNow(Date.now());
    const interval = window.setInterval(() => setNow(Date.now()), 100);
    return () => window.clearInterval(interval);
  }, [active, ms, syncedAt]);
  if (ms === null) return null;
  if (!active) return ms;
  const elapsed = Math.max(0, now - syncedAt);
  return Math.max(0, ms - elapsed);
}

export function useLocalStorageString(key: string, fallback = ''): [string, (value: string) => void] {
  const [value, setValue] = useState(() => localStorage.getItem(key) ?? fallback);
  const update = (next: string) => {
    setValue(next);
    localStorage.setItem(key, next);
  };
  return [value, update];
}

export function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

export function useTts(language: 'ru' | 'en', onError?: (message: string) => void) {
  const [speakingKey, setSpeakingKey] = useState<string | null>(null);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const errorRef = useRef(onError);
  errorRef.current = onError;
  const languageRef = useRef(language);
  languageRef.current = language;
  const queueRef = useRef<ReturnType<typeof createSpeechQueue> | null>(null);
  if (!queueRef.current) {
    queueRef.current = createSpeechQueue();
  }

  useEffect(() => {
    const queue = queueRef.current!;
    queue.setHandlers({
      onSpeaking: (key) => {
        setSpeakingKey(key);
        if (key !== null) setVoiceError(null);
      },
      onError: (_key, err) => {
        const info = err.code === 'autoplay_blocked' ? 'autoplay_blocked' : err.message;
        setVoiceError(info);
        if (errorRef.current) errorRef.current(info);
      },
    });
    return () => {
      queue.setHandlers({});
      queue.clear();
    };
  }, []);

  const speak = (key: string, text: string) => {
    queueRef.current?.enqueue({ key, text, language: languageRef.current });
  };

  const speakNow = (key: string, text: string) => {
    queueRef.current?.replace({ key, text, language: languageRef.current });
  };

  const stop = () => {
    queueRef.current?.clear();
    setSpeakingKey(null);
  };

  const clearVoiceError = () => setVoiceError(null);

  return { speakingKey, voiceError, clearVoiceError, speak, speakNow, stop };
}

export function useAutoScroll<T extends HTMLElement>(dep: unknown) {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    if (ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [dep]);
  return ref;
}
