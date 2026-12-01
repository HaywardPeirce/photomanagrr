import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { LibraryPage } from './pages/LibraryPage'
import { AlbumsPage } from './pages/AlbumsPage'
import { AlbumDetailPage } from './pages/AlbumDetailPage'
import { PeoplePage } from './pages/PeoplePage'
import { SettingsPage } from './pages/SettingsPage'

/** Jobs and Logs used to be top-level pages; old links (and their filters)
 *  still land in the right place. */
function MovedToSettings({ to }: { to: string }) {
  const { search } = useLocation()
  return <Navigate to={`${to}${search}`} replace />
}

function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to="/library" replace />} />
        <Route path="/library" element={<LibraryPage />} />
        <Route path="/library/:photoId" element={<LibraryPage />} />
        <Route path="/albums" element={<AlbumsPage />} />
        <Route path="/albums/:albumId" element={<AlbumDetailPage />} />
        <Route path="/albums/:albumId/:photoId" element={<AlbumDetailPage />} />
        <Route path="/people" element={<PeoplePage />} />
        <Route path="/people/:personId" element={<PeoplePage />} />
        <Route path="/jobs" element={<MovedToSettings to="/settings/jobs" />} />
        <Route path="/logs" element={<MovedToSettings to="/settings/logs" />} />
        <Route path="/logs/app" element={<MovedToSettings to="/settings/logs/app" />} />
        <Route path="/settings" element={<Navigate to="/settings/library" replace />} />
        <Route path="/settings/:tab" element={<SettingsPage />} />
        <Route path="/settings/:tab/:view" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/library" replace />} />
      </Route>
    </Routes>
  )
}

export default App
