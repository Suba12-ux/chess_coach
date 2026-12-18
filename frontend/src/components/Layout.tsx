import { useEffect } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import { api } from '../api';
import { useI18n } from '../i18n';
import type { Settings } from '../types';

const NAV_ITEMS = [
  { to: '/', key: 'nav.home', end: true },
  { to: '/play', key: 'nav.play' },
  { to: '/puzzles', key: 'nav.puzzles' },
  { to: '/learn', key: 'nav.learn' },
  { to: '/openings', key: 'nav.openings' },
  { to: '/endgames', key: 'nav.endgames' },
  { to: '/analysis', key: 'nav.analysis' },
  { to: '/history', key: 'nav.history' },
  { to: '/settings', key: 'nav.settings' },
];

export default function Layout() {
  const { t, lang, setLang } = useI18n();

  useEffect(() => {
    document.documentElement.lang = lang;
    api
      .get<Settings>('/api/settings')
      .then((settings) => {
        if (settings.nickname) localStorage.setItem('chess_trainer_nickname', settings.nickname);
        if (settings.board_theme) document.documentElement.dataset.boardTheme = settings.board_theme;
        if (!localStorage.getItem('chess_trainer_lang') && settings.language) setLang(settings.language);
      })
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function toggleLanguage() {
    const next = lang === 'ru' ? 'en' : 'ru';
    setLang(next);
    api.put('/api/settings', { language: next }).catch(() => undefined);
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/" className="brand">
            <span className="brand-mark">♞</span>
            <span>{t('app.name')}</span>
          </Link>
          <nav className="main-nav">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) => `nav-link ${isActive ? 'nav-link-active' : ''}`}
              >
                {t(item.key)}
              </NavLink>
            ))}
          </nav>
          <button type="button" className="lang-btn" onClick={toggleLanguage} title={t('settings.language')}>
            {lang === 'ru' ? 'RU / EN' : 'EN / RU'}
          </button>
        </div>
      </header>
      <main className="page-container">
        <Outlet />
      </main>
      <footer className="footer">
        <span>Chess Trainer · Stockfish + python-chess · {new Date().getFullYear()}</span>
      </footer>
    </div>
  );
}
