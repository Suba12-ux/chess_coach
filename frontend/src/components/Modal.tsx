import type { ReactNode } from 'react';
import { useEffect } from 'react';
import { useI18n } from '../i18n';
import type { GameState } from '../types';
import { reasonText, resultText } from '../utils';

export function Modal({
  title,
  children,
  onClose,
  wide = false,
}: {
  title: string;
  children: ReactNode;
  onClose?: () => void;
  wide?: boolean;
}) {
  const { t } = useI18n();
  useEffect(() => {
    if (!onClose) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className={`modal ${wide ? 'modal-wide' : ''}`} onClick={(event) => event.stopPropagation()}>
        <div className="modal-header">
          <h3>{title}</h3>
          {onClose && (
            <button type="button" className="icon-btn" aria-label={t('common.close')} onClick={onClose}>
              ✕
            </button>
          )}
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  );
}

export function resultOutcome(
  game: GameState,
  perspective: 'white' | 'black' | null,
): 'win' | 'loss' | 'draw' | null {
  if (!game.result) return null;
  if (game.result === '1/2-1/2') return 'draw';
  if (!perspective) return null;
  if (game.result === '1-0') return perspective === 'white' ? 'win' : 'loss';
  if (game.result === '0-1') return perspective === 'black' ? 'win' : 'loss';
  return null;
}

export function GameOverModal({
  game,
  perspective,
  onClose,
  onNewGame,
  onReview,
  onRematch,
  extraActions,
}: {
  game: GameState;
  perspective: 'white' | 'black' | null;
  onClose: () => void;
  onNewGame?: () => void;
  onReview?: () => void;
  onRematch?: () => void;
  extraActions?: ReactNode;
}) {
  const { t, lang } = useI18n();
  const outcome = resultOutcome(game, perspective);
  const endgame = game.endgame;
  const title = endgame
    ? endgame.status === 'success'
      ? t('play.endgameSuccess')
      : t('play.endgameFailed')
    : outcome
      ? t(`result.${outcome}`)
      : resultText(game.result, lang);
  const subtitle = endgame
    ? (endgame.reason || '') + ` · ${t('play.endgameMoves')}: ${endgame.player_moves}/${endgame.max_moves}`
    : `${resultText(game.result, lang)}${game.result_reason ? ` · ${reasonText(game.result_reason, lang)}` : ''}`;
  return (
    <Modal title={endgame ? title : `${t('modal.gameOver')} — ${title}`} onClose={onClose}>
      <div className="gameover-body">
        <div className={`gameover-result outcome-${endgame ? endgame.status : outcome || 'draw'}`}>{title}</div>
        <div className="muted">{subtitle}</div>
        <div className="gameover-actions">
          {onReview && (
            <button type="button" className="btn btn-primary" onClick={onReview}>
              {t('modal.analysis')}
            </button>
          )}
          {onRematch && (
            <button type="button" className="btn" onClick={onRematch}>
              {t('modal.rematch')}
            </button>
          )}
          {onNewGame && (
            <button type="button" className="btn" onClick={onNewGame}>
              {t('modal.newGame')}
            </button>
          )}
          {extraActions}
          <button type="button" className="btn btn-ghost" onClick={onClose}>
            {t('common.close')}
          </button>
        </div>
      </div>
    </Modal>
  );
}
