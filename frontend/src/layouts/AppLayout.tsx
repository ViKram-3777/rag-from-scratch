import { NavLink, Outlet } from 'react-router-dom'
import { ThemeToggle } from '../components/ThemeToggle'
import { Button } from '../components/ui'
import { useAuth } from '../services/auth'

const link = ({ isActive }: { isActive: boolean }) =>
  `block rounded-md px-3 py-2 text-sm font-medium ${isActive ? 'bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300' : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'}`

export default function AppLayout() {
  const { user, logout } = useAuth()
  return (
    <div className="min-h-screen md:flex">
      <aside className="hidden w-60 shrink-0 flex-col justify-between border-r border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 md:flex">
        <div>
          <div className="mb-6 px-3 text-lg font-bold tracking-tight">RAG from Scratch</div>
          <nav aria-label="Main" className="space-y-1">
            <NavLink to="/knowledge-bases" className={link}>Knowledge bases</NavLink>
            <a href="/docs" target="_blank" rel="noreferrer" className="block rounded-md px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800">API docs ↗</a>
          </nav>
        </div>
        <div className="space-y-3">
          <ThemeToggle />
          <div className="truncate px-1 text-xs text-slate-500" title={user?.email}>{user?.email}</div>
          <Button variant="secondary" size="sm" onClick={logout} className="w-full">Sign out</Button>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900 md:hidden">
          <NavLink to="/knowledge-bases" className="font-bold">RAG from Scratch</NavLink>
          <div className="flex items-center gap-2"><ThemeToggle /><Button size="sm" variant="secondary" onClick={logout}>Sign out</Button></div>
        </header>
        <main className="mx-auto max-w-6xl p-4 md:p-8"><Outlet /></main>
      </div>
    </div>
  )
}