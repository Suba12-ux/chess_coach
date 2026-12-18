import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { useI18n } from '../i18n';
import Board from '../components/Board';
import type { Lesson, Settings } from '../types';

interface CheckResponse {
  correct: boolean;
  kind: string;
  uci?: string;
  san?: string;
  expected_uci?: string;
  expected_san?: string;
  fen_after?: string;
  message: { ru: string; en: string };
  hint?: { ru: string; en: string };
  progress: { step: number; completed: boolean };
}

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

export default function LessonPage() {
  const { lessonId } = useParams();
  const { t, bi } = useI18n();
  const [lesson, setLesson] = useState<Lesson | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [stepIndex, setStepIndex] = useState(0);
  const [boardFen, setBoardFen] = useState(START_FEN);
  const [selectedOption, setSelectedOption] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ correct: boolean; message: string; hint?: string } | null>(null);
  const [answered, setAnswered] = useState(false);
  const [progress, setProgress] = useState({ step: 0, completed: false });
  const [error, setError] = useState('');
  const [checking, setChecking] = useState(false);
  const [boardKey, setBoardKey] = useState(0);

  useEffect(() => {
    if (!lessonId) return;
    Promise.all([
      api.get<Lesson>(`/api/lessons/${lessonId}`),
      api.get<Settings>('/api/settings').catch(() => null),
    ])
      .then(([loaded, st]) => {
        setLesson(loaded);
        setSettings(st);
        const startStep = loaded.progress.completed ? 0 : Math.min(loaded.progress.step, loaded.steps.length - 1);
        setStepIndex(startStep);
        setProgress(loaded.progress);
        setError('');
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, [lessonId]);

  const step = lesson?.steps[stepIndex];

  useEffect(() => {
    if (!step) return;
    setSelectedOption(null);
    setFeedback(null);
    setAnswered(false);
    if (step.kind === 'move' && step.fen) {
      setBoardFen(step.fen);
    } else if (step.fen) {
      setBoardFen(step.fen);
    } else {
      setBoardFen(START_FEN);
    }
    setBoardKey((key) => key + 1);
  }, [step, stepIndex]);

  const finished = Boolean(lesson && stepIndex >= lesson.steps.length);

  async function checkStep(payload: { uci?: string; answer?: string }) {
    if (!lesson || !step || !lessonId) return;
    setChecking(true);
    try {
      const response = await api.post<CheckResponse>(`/api/lessons/${lessonId}/check`, {
        step: stepIndex,
        ...payload,
      });
      setProgress(response.progress);
      if (response.correct) {
        setAnswered(true);
        setFeedback({ correct: true, message: bi(response.message) });
        if (step.kind === 'move' && response.fen_after) {
          setBoardFen(response.fen_after);
        }
      } else {
        setFeedback({
          correct: false,
          message: bi(response.message),
          hint: response.hint ? bi(response.hint) : step.hint ? bi(step.hint) : undefined,
        });
        if (step.kind === 'move') {
          setBoardFen(step.fen || START_FEN);
          setBoardKey((key) => key + 1);
        }
      }
      setError('');
    } catch (err) {
      setFeedback({ correct: false, message: err instanceof ApiError ? err.message : String(err) });
    } finally {
      setChecking(false);
    }
  }

  function handleMove(move: { from: string; to: string; promotion?: string }) {
    if (!step || step.kind !== 'move' || answered) return;
    const uci = `${move.from}${move.to}${move.promotion || ''}`;
    checkStep({ uci });
  }

  function nextStep() {
    if (!lesson) return;
    if (stepIndex + 1 >= lesson.steps.length) {
      setStepIndex(lesson.steps.length);
      setProgress((prev) => ({ step: lesson.steps.length, completed: true }));
    } else {
      setStepIndex((index) => index + 1);
    }
  }

  async function restart() {
    if (!lessonId) return;
    try {
      const res = await api.post<{ step: number; completed: boolean }>(`/api/lessons/${lessonId}/reset`);
      setStepIndex(0);
      setProgress(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  if (error && !lesson) {
    return (
      <div className="page">
        <div className="alert alert-error">{error}</div>
        <Link className="btn" to="/learn">{t('learn.backToLessons')}</Link>
      </div>
    );
  }
  if (!lesson) return <div className="page muted">{t('common.loading')}</div>;

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <Link to="/learn" className="link small">← {t('learn.backToLessons')}</Link>
          <h1>{bi(lesson.title)}</h1>
          <p className="muted">{bi(lesson.chapter_title)} · {bi(lesson.description)}</p>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={restart}>
          {t('learn.reset')}
        </button>
      </div>

      <div className="lesson-layout">
        <div className="lesson-board-col">
          {!finished && step && step.kind !== 'quiz' ? (
            <Board
              key={boardKey}
              fen={boardFen}
              orientation="white"
              interactive={step.kind === 'move' && !answered}
              legalMoves={null}
              onMove={handleMove}
              lastMove={null}
              showCoordinates={settings?.coordinates ?? true}
              legalHighlight={settings?.legal_moves ?? true}
              autoPromote={settings?.auto_promote ?? false}
            />
          ) : (
            <div className="lesson-complete-card card">
              <div className="complete-icon">{finished ? '🎉' : '❓'}</div>
              <h2>{finished ? t('learn.lessonDone') : t('learn.quiz')}</h2>
              {finished && (
                <>
                  <p className="muted">{bi(lesson.title)}</p>
                  <div className="lesson-complete-actions">
                    <Link className="btn btn-primary" to="/learn">{t('learn.continueNext')}</Link>
                    <button type="button" className="btn" onClick={restart}>{t('learn.reset')}</button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>

        <div className="lesson-panel card">
          {!finished && step ? (
            <>
              <div className="lesson-progress-head">
                <span className="badge">{step.kind === 'read' ? t('learn.read') : step.kind === 'move' ? t('learn.makeMove') : t('learn.quiz')}</span>
                <span className="muted">
                  {t('learn.step')} {stepIndex + 1} {t('learn.of')} {lesson.steps.length}
                </span>
              </div>
              <div className="progress-bar">
                <div className="progress-fill" style={{ width: `${((stepIndex + (answered ? 1 : 0)) / lesson.steps.length) * 100}%` }} />
              </div>
              <div className="lesson-text">{bi(step.text)}</div>

              {step.kind === 'read' && (
                <div className="lesson-actions">
                  <button type="button" className="btn btn-primary" onClick={() => checkStep({})} disabled={checking}>
                    {checkedRead(stepIndex, lesson) ? t('learn.nextStep') : t('learn.check')}
                  </button>
                </div>
              )}

              {step.kind === 'move' && (
                <div className="lesson-move-help">
                  {step.fen && step.uci && (
                    <div className="muted small">
                      {t('learn.makeMove')}
                    </div>
                  )}
                  {feedback && (
                    <div className={`alert ${feedback.correct ? 'alert-success' : 'alert-warning'}`}>
                      {feedback.message}
                      {feedback.hint && !feedback.correct && <div className="hint-line">{feedback.hint}</div>}
                    </div>
                  )}
                </div>
              )}

              {step.kind === 'quiz' && step.options && (
                <div className="quiz-options">
                  {step.options.map((option) => (
                    <button
                      key={option.id}
                      type="button"
                      className={`quiz-option ${selectedOption === option.id ? 'quiz-option-selected' : ''} ${answered && option.id === step.correct ? 'quiz-option-correct' : ''}`}
                      disabled={answered}
                      onClick={() => setSelectedOption(option.id)}
                    >
                      {bi(option.text)}
                    </button>
                  ))}
                  {feedback && (
                    <div className={`alert ${feedback.correct ? 'alert-success' : 'alert-warning'}`}>{feedback.message}</div>
                  )}
                  {!answered && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={!selectedOption || checking}
                      onClick={() => selectedOption && checkStep({ answer: selectedOption })}
                    >
                      {t('learn.check')}
                    </button>
                  )}
                </div>
              )}

              {error && <div className="alert alert-error">{error}</div>}

              {step.kind === 'read' && answered && (
                <div className="lesson-actions">
                  <button type="button" className="btn btn-primary" onClick={nextStep}>{t('learn.nextStep')}</button>
                </div>
              )}
              {step.kind === 'move' && answered && (
                <div className="lesson-actions">
                  <button type="button" className="btn btn-primary" onClick={nextStep}>
                    {stepIndex + 1 >= lesson.steps.length ? t('learn.finishLesson') : t('learn.nextStep')}
                  </button>
                </div>
              )}
              {step.kind === 'quiz' && answered && (
                <div className="lesson-actions">
                  <button type="button" className="btn btn-primary" onClick={nextStep}>
                    {stepIndex + 1 >= lesson.steps.length ? t('learn.finishLesson') : t('learn.nextStep')}
                  </button>
                </div>
              )}
            </>
          ) : (
            <div>
              <div className="lesson-progress-head">
                <span className="badge badge-success">✓ {t('learn.completed')}</span>
                <span className="muted">{bi(lesson.title)}</span>
              </div>
              <p className="muted">{t('learn.lessonDone')}</p>
              <Link className="btn btn-primary" to="/learn">{t('learn.continueNext')}</Link>
            </div>
          )}
        </div>
      </div>
      {lesson && progress.completed && !finished && (
        <div className="muted small lesson-foot-note">{t('learn.completed')}: {progress.step}/{lesson.steps.length}</div>
      )}
    </div>
  );
}

function checkedRead(_step: number, _lesson: Lesson): boolean {
  return false;
}
