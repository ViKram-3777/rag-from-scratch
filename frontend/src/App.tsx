import { Navigate, Route, Routes } from 'react-router-dom'
import { ProtectedRoute, PublicOnly } from './components/RouteGuards'
import { EmptyState } from './components/ui'
import AppLayout from './layouts/AppLayout'
import DatasetPage from './pages/DatasetPage'
import EvaluationPage from './pages/EvaluationPage'
import KnowledgeBasePage from './pages/KnowledgeBasePage'
import KnowledgeBasesPage from './pages/KnowledgeBasesPage'
import LoginPage from './pages/LoginPage'
import PipelinePage from './pages/PipelinePage'
import PlaygroundPage from './pages/PlaygroundPage'
import RegisterPage from './pages/RegisterPage'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<PublicOnly><LoginPage /></PublicOnly>} />
      <Route path="/register" element={<PublicOnly><RegisterPage /></PublicOnly>} />
      <Route element={<ProtectedRoute><AppLayout /></ProtectedRoute>}>
        <Route index element={<Navigate to="/knowledge-bases" replace />} />
        <Route path="/knowledge-bases" element={<KnowledgeBasesPage />} />
        <Route path="/knowledge-bases/:kbId" element={<KnowledgeBasePage />} />
        <Route path="/knowledge-bases/:kbId/playground" element={<PlaygroundPage />} />
        <Route path="/knowledge-bases/:kbId/pipeline" element={<PipelinePage />} />
        <Route path="/knowledge-bases/:kbId/evaluation" element={<EvaluationPage />} />
        <Route path="/knowledge-bases/:kbId/evaluation/:datasetId" element={<DatasetPage />} />
        <Route path="*" element={<EmptyState title="Page not found" />} />
      </Route>
    </Routes>
  )
}