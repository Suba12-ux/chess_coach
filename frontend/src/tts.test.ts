import { afterEach, describe, expect, it, vi } from 'vitest';
import { createSpeechQueue, speakText, stopSpeaking, TtsError } from './tts';

class FakeAudio {
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;
  paused = true;
  ended = false;
  src: string;
  playImpl: () => Promise<void>;

  constructor(src: string) {
    this.src = src;
    this.playImpl = () => Promise.resolve();
  }

  pause() {
    this.paused = true;
  }

  play() {
    return this.playImpl().then(() => {
      this.paused = false;
      setTimeout(() => {
        this.ended = true;
        this.onended?.();
      }, 0);
    });
  }
}

let lastAudio: FakeAudio | null = null;

function installAudioStub(playImpl?: () => Promise<void>) {
  lastAudio = null;
  const Stub = class extends FakeAudio {
    constructor(src: string) {
      super(src);
      lastAudio = this;
      if (playImpl) this.playImpl = playImpl;
    }
  };
  vi.stubGlobal('Audio', Stub);
  vi.stubGlobal('URL', {
    ...URL,
    createObjectURL: vi.fn(() => 'blob:test-audio'),
    revokeObjectURL: vi.fn(),
  });
}

afterEach(() => {
  stopSpeaking();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('tts client', () => {
  it('retries once after a 503 and then plays audio', async () => {
    installAudioStub();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Сервис озвучки недоступен' }), {
          status: 503,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(new Response(new Blob(['mp3'], { type: 'audio/mpeg' }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);

    await speakText('Привет', 'ru');

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(lastAudio?.src).toBe('blob:test-audio');
    expect(lastAudio?.ended).toBe(true);
  }, 10000);

  it('reports blocked autoplay as a dedicated error code', async () => {
    installAudioStub(() => Promise.reject({ name: 'NotAllowedError' }));
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(new Response(new Blob(['mp3']), { status: 200 })));
    vi.stubGlobal('fetch', fetchMock);

    await expect(speakText('Привет', 'ru')).rejects.toMatchObject({ code: 'autoplay_blocked' });
    await expect(speakText('Привет', 'ru')).rejects.toBeInstanceOf(TtsError);
  });

  it('does not retry after a hard error status', async () => {
    installAudioStub();
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Пустой текст' }), {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    await expect(speakText('Привет', 'ru')).rejects.toThrow('Пустой текст');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('falls back to browser speech synthesis when the TTS service fails', async () => {
    class FakeUtterance {
      text: string;
      lang = '';
      rate = 1;
      voice: unknown = null;
      onstart: (() => void) | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;

      constructor(text: string) {
        this.text = text;
      }
    }
    const speakSpy = vi.fn((utterance: FakeUtterance) => {
      setTimeout(() => {
        utterance.onstart?.();
        utterance.onend?.();
      }, 0);
    });
    const synth = {
      getVoices: () => [{ lang: 'ru-RU', name: 'Test Voice' }],
      cancel: vi.fn(),
      speak: speakSpy,
    };
    vi.stubGlobal('window', { speechSynthesis: synth });
    vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance);
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Сервис озвучки недоступен' }), {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    await speakText('Привет', 'ru');

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(speakSpy).toHaveBeenCalledTimes(1);
    const utterance = speakSpy.mock.calls[0][0] as FakeUtterance;
    expect(utterance.text).toBe('Привет');
    expect(utterance.rate).toBe(1.35);
  });

  it('speaks queued items sequentially and keeps going after an error', async () => {
    const calls: string[] = [];
    const errors: string[] = [];
    const speaking: (string | null)[] = [];
    const holder: { release?: () => void } = {};
    const queue = createSpeechQueue((text) => {
      calls.push(text);
      if (text === 'one') {
        return new Promise<void>((resolve) => {
          holder.release = resolve;
        });
      }
      if (text === 'bad') return Promise.reject(new TtsError('failed'));
      return Promise.resolve();
    });
    queue.setHandlers({
      onSpeaking: (key) => speaking.push(key),
      onError: (key) => errors.push(key),
    });
    queue.enqueue({ key: '1', text: 'one', language: 'ru' });
    queue.enqueue({ key: '2', text: 'bad', language: 'ru' });
    queue.enqueue({ key: '3', text: 'three', language: 'ru' });
    expect(calls).toEqual(['one']);
    holder.release?.();
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(calls).toEqual(['one', 'bad', 'three']);
    expect(errors).toEqual(['2']);
    expect(speaking).toEqual(['1', '2', '3', null]);
  });

  it('replaces the queue and drops pending items for immediate playback', async () => {
    const calls: string[] = [];
    const holder: { release?: () => void } = {};
    const queue = createSpeechQueue((text) => {
      calls.push(text);
      if (text === 'first') {
        return new Promise<void>((resolve) => {
          holder.release = resolve;
        });
      }
      return Promise.resolve();
    });
    queue.enqueue({ key: '1', text: 'first', language: 'ru' });
    queue.enqueue({ key: '2', text: 'second', language: 'ru' });
    queue.enqueue({ key: '3', text: 'third', language: 'ru' });
    queue.replace({ key: 'now', text: 'now', language: 'ru' });
    expect(calls).toEqual(['first', 'now']);
    holder.release?.();
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(calls).toEqual(['first', 'now']);
    queue.clear();
  });
});
