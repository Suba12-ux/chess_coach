import { Link } from 'react-router-dom';
import { useI18n } from '../i18n';
import type { MoveCommentary } from '../types';

interface CoachPanelProps {
  comment: MoveCommentary | null;
  loading?: boolean;
  error?: string;
  voiceError?: string | null;
  speaking?: boolean;
  onSpeak?: () => void;
  onStop?: () => void;
  hint?: string;
  className?: string;
}

export default function CoachPanel({
  comment,
  loading = false,
  error,
  voiceError,
  speaking = false,
  onSpeak,
  onStop,
  hint,
  className = '',
}: CoachPanelProps) {
  const { t } = useI18n();
  const hasComment = Boolean(comment && comment.strength && comment.prospects && comment.key_idea);

  return (
    <div className={`card coach-card ${className}`}>
      <div className="card-head">
        <div className="panel-subtitle">
          {t('coach.title')}
          {comment ? ` · ${t('coach.move')} ${comment.san}` : ''}
        </div>
        {hasComment && (onSpeak || onStop) && (
          <button
            type="button"
            className="btn btn-sm"
            onClick={speaking ? onStop : onSpeak}
            title={speaking ? t('coach.stop') : t('coach.replay')}
          >
            {speaking ? t('coach.stop') : t('coach.speak')}
          </button>
        )}
      </div>
      {hint && !comment && !loading && !error && <div className="muted small">{hint}</div>}
      {loading && <div className="muted small coach-loading">{t('coach.thinking')}</div>}
      {error && <div className="alert alert-error small">{error}</div>}
      {hasComment && comment && (
        <div className="coach-criteria">
          <div className="coach-criterion">
            <div className="coach-criterion-label">{t('coach.strength')}</div>
            <p>{comment.strength}</p>
          </div>
          <div className="coach-criterion">
            <div className="coach-criterion-label">{t('coach.prospects')}</div>
            <p>{comment.prospects}</p>
          </div>
          <div className="coach-criterion">
            <div className="coach-criterion-label">{t('coach.keyIdea')}</div>
            <p>{comment.key_idea}</p>
          </div>
          {comment.warning && (
            <div className="muted small coach-warning">
              {comment.warning === 'deepseek_key_missing' ? (
                <>
                  {t('coach.keyMissing')}{' '}
                  <Link to="/settings">{t('nav.settings')}</Link>
                </>
              ) : (
                t('coach.localFallback')
              )}
            </div>
          )}
          {voiceError && (
            <div className="muted small coach-warning">
              {voiceError === 'autoplay_blocked'
                ? t('coach.autoplayBlocked')
                : `${t('coach.voiceUnavailable')}: ${voiceError}`}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
