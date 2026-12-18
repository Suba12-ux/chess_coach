import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useI18n } from '../i18n';
import type { LessonChapter } from '../types';

export default function LearnPage() {
  const { t, bi } = useI18n();
  const [chapters, setChapters] = useState<LessonChapter[]>([]);
  const [error, setError] = useState('');

  useEffect(() => {
    api
      .get<{ chapters: LessonChapter[] }>('/api/lessons')
      .then((data) => setChapters(data.chapters))
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, []);

  const totalLessons = chapters.reduce((sum, chapter) => sum + chapter.lessons.length, 0);
  const completed = chapters.reduce(
    (sum, chapter) => sum + chapter.lessons.filter((lesson) => lesson.progress.completed).length,
    0,
  );

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('learn.title')}</h1>
          <p className="muted">{t('learn.subtitle')}</p>
        </div>
        {totalLessons > 0 && (
          <div className="progress-pill">
            {t('learn.completed')}: {completed}/{totalLessons}
          </div>
        )}
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {chapters.map((chapter) => (
        <section className="chapter-section" key={chapter.id}>
          <div className="chapter-head">
            <div>
              <h2>{bi(chapter.title)}</h2>
              <p className="muted">{bi(chapter.description)}</p>
            </div>
          </div>
          <div className="cards-grid">
            {chapter.lessons.map((lesson) => {
              const pct = lesson.step_count > 0 ? Math.round((Math.min(lesson.progress.step, lesson.step_count) / lesson.step_count) * 100) : 0;
              return (
                <Link
                  key={lesson.id}
                  to={`/learn/${lesson.id}`}
                  className={`card lesson-card ${lesson.progress.completed ? 'lesson-done' : ''}`}
                >
                  <div className="lesson-card-head">
                    <h3>{bi(lesson.title)}</h3>
                    {lesson.progress.completed && <span className="badge badge-success">✓ {t('learn.completed')}</span>}
                  </div>
                  <p className="muted">{bi(lesson.description)}</p>
                  <div className="progress-bar">
                    <div className="progress-fill" style={{ width: `${lesson.progress.completed ? 100 : pct}%` }} />
                  </div>
                  <div className="lesson-card-foot">
                    <span className="muted small">
                      {Math.min(lesson.progress.step, lesson.step_count)} / {lesson.step_count}
                    </span>
                    <span className="link">{t('common.open')} →</span>
                  </div>
                </Link>
              );
            })}
          </div>
        </section>
      ))}
      {chapters.length === 0 && !error && <div className="muted">{t('common.loading')}</div>}
    </div>
  );
}
