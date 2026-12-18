import { useI18n } from '../i18n';
import type { MoveCategory } from '../types';

const SYMBOLS: Record<MoveCategory, string> = {
  best: '★',
  excellent: '!',
  good: '✓',
  inaccuracy: '?!',
  mistake: '?',
  blunder: '??',
};

export default function StrengthBadge({
  category,
  evalText,
  cpLoss,
  accuracy,
  showLabel = false,
}: {
  category: MoveCategory;
  evalText?: string | null;
  cpLoss?: number;
  accuracy?: number;
  showLabel?: boolean;
}) {
  const { t } = useI18n();
  const titleParts = [t(`cat.${category}`)];
  if (cpLoss !== undefined) titleParts.push(`−${Math.round(cpLoss)} cp`);
  if (accuracy !== undefined) titleParts.push(`${accuracy.toFixed(1)}%`);
  if (evalText) titleParts.push(evalText);
  return (
    <span className={`strength-badge strength-${category}`} title={titleParts.join(' · ')}>
      <span className="strength-symbol">{SYMBOLS[category]}</span>
      {showLabel && <span className="strength-label">{t(`cat.${category}`)}</span>}
    </span>
  );
}
