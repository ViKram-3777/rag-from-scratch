import { Navigate, Route, Routes } from 'react-router-dom'
import { ProtectedRoute } from './components/RouteGuards'
import { EmptyState } from './components/ui'
import AppLayout from './layouts/AppLayout'

export default function App() {
  return (
    <Routes>
      <Route element={<ProtectedRoute><AppLayout /></ProtectedRoute>}>
        <Route index element={<Navigate to="/knowledge-bases" replace />} />
        <Route path="*" element={<EmptyState title="Page not found" />} />
      </Route>
    </Routes>
  )
}