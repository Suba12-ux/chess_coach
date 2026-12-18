let audioContext: AudioContext | null = null;

function getContext(): AudioContext | null {
  try {
    if (!audioContext) {
      const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!Ctor) return null;
      audioContext = new Ctor();
    }
    if (audioContext.state === 'suspended') void audioContext.resume();
    return audioContext;
  } catch {
    return null;
  }
}

export function playSound(kind: 'move' | 'capture' | 'check' | 'end'): void {
  const ctx = getContext();
  if (!ctx) return;
  const now = ctx.currentTime;
  const specs: Record<string, { freq: number; duration: number; type: OscillatorType; gain: number; delay?: number }[]> = {
    move: [{ freq: 420, duration: 0.07, type: 'sine', gain: 0.08 }],
    capture: [
      { freq: 250, duration: 0.08, type: 'triangle', gain: 0.12 },
      { freq: 170, duration: 0.09, type: 'triangle', gain: 0.08, delay: 0.04 },
    ],
    check: [
      { freq: 660, duration: 0.09, type: 'sine', gain: 0.1 },
      { freq: 880, duration: 0.12, type: 'sine', gain: 0.1, delay: 0.09 },
    ],
    end: [
      { freq: 523, duration: 0.12, type: 'sine', gain: 0.1 },
      { freq: 659, duration: 0.12, type: 'sine', gain: 0.1, delay: 0.1 },
      { freq: 784, duration: 0.2, type: 'sine', gain: 0.1, delay: 0.2 },
    ],
  };
  for (const spec of specs[kind]) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    const start = now + (spec.delay || 0);
    osc.type = spec.type;
    osc.frequency.value = spec.freq;
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(spec.gain, start + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + spec.duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(start);
    osc.stop(start + spec.duration + 0.02);
  }
}
