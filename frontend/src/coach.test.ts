import { describe, expect, it } from 'vitest';
import { commentarySpeechText } from './coach';

describe('coach', () => {
  it('builds compact speech text from the first sentence of each criterion', () => {
    const comment = {
      san: 'e4',
      strength: 'Сильный ход. Движок доволен.',
      prospects: 'Равная игра.',
      key_idea: 'Захват центра. План движка: e4 e5.',
    };
    expect(commentarySpeechText(comment)).toBe('e4. Сильный ход. Равная игра. Захват центра.');
  });

  it('clips very long phrases for voice playback', () => {
    const long = 'Очень длинное описание хода '.repeat(10).trim() + '.';
    const text = commentarySpeechText({
      san: 'Nf3',
      strength: long,
      prospects: 'Ровно.',
      key_idea: 'Развитие.',
    });
    expect(text.length).toBeLessThan(220);
    expect(text).toContain('…');
  });
});
