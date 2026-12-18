import { Route, Routes } from 'react-router-dom';
import Layout from './components/Layout';
import HomePage from './pages/HomePage';
import PlayPage from './pages/PlayPage';
import RoomPage from './pages/RoomPage';
import AnalysisPage from './pages/AnalysisPage';
import PuzzlesPage from './pages/PuzzlesPage';
import LearnPage from './pages/LearnPage';
import LessonPage from './pages/LessonPage';
import OpeningsPage from './pages/OpeningsPage';
import EndgamesPage from './pages/EndgamesPage';
import HistoryPage from './pages/HistoryPage';
import SettingsPage from './pages/SettingsPage';

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<HomePage />} />
        <Route path="/play" element={<PlayPage />} />
        <Route path="/room/:code" element={<RoomPage />} />
        <Route path="/analysis" element={<AnalysisPage />} />
        <Route path="/analysis/:gameId" element={<AnalysisPage />} />
        <Route path="/puzzles" element={<PuzzlesPage />} />
        <Route path="/learn" element={<LearnPage />} />
        <Route path="/learn/:lessonId" element={<LessonPage />} />
        <Route path="/openings" element={<OpeningsPage />} />
        <Route path="/endgames" element={<EndgamesPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<HomePage />} />
      </Route>
    </Routes>
  );
}
