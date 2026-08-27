import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import AdminConsole from './pages/AdminConsole'
import AdminLogin from './pages/AdminLogin'
import LandingPage from './pages/LandingPage'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/admin/login" element={<AdminLogin />} />
        <Route path="/admin" element={<AdminConsole />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
