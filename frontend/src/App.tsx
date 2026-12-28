import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, NavLink, Outlet, Route, Routes } from 'react-router-dom'

import { ThemeToggle } from '@/components/ThemeToggle'
import { Library } from '@/pages/Library'
import { PhotoDetail } from '@/pages/PhotoDetail'
import { PostEditor } from '@/pages/PostEditor'
import { Search } from '@/pages/Search'
import { Settings } from '@/pages/Settings'
import { Wrapped } from '@/pages/Wrapped'
import { cn } from '@/lib/utils'

const queryClient = new QueryClient()

function NavItem({ to, children }: { to: string; children: string }) {
  return (
    <NavLink
      to={to}
      end={to === '/'}
      className={({ isActive }) =>
        cn(
          'font-sans text-sm font-medium tracking-wide transition-colors',
          isActive ? 'text-foreground' : 'text-muted-foreground hover:text-foreground',
        )
      }
    >
      {children}
    </NavLink>
  )
}

function Layout() {
  return (
    <div className="min-h-screen bg-background">
      <header className="border-b border-border">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <NavLink to="/" className="font-serif text-xl font-medium text-foreground">
            Photo Journal
          </NavLink>
          <nav className="flex items-center gap-6">
            <NavItem to="/">Library</NavItem>
            <NavItem to="/search">Search</NavItem>
            <NavItem to="/wrapped">Wrapped</NavItem>
            <NavItem to="/settings">Settings</NavItem>
            <ThemeToggle />
          </nav>
        </div>
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  )
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<Library />} />
            <Route path="/photos/:photoRef" element={<PhotoDetail />} />
            <Route path="/posts/:postId" element={<PostEditor />} />
            <Route path="/search" element={<Search />} />
            <Route path="/settings" element={<Settings />} />
          </Route>
          {/* Full-screen story, so outside the header layout. */}
          <Route path="/wrapped" element={<Wrapped />} />
          <Route path="/wrapped/:year" element={<Wrapped />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}

export default App
