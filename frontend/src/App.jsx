import { useEffect, useState } from 'react';
import { Navigate, NavLink, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { useAuth } from './auth';
import api from './api';
import { Loading } from './ui';
import Auth from './pages/Auth';
import { Dashboard, Notifications, Policies } from './pages/Dashboard';
import { ClaimDetail, ClaimList, NewClaim } from './pages/Claims';

function Layout() {
  const { user, logout } = useAuth();
  const staff = user.role !== 'policyholder';
  const loc = useLocation();
  const [unread, setUnread] = useState(0);
  const refresh = () => api.get('/notifications/unread-count/').then(r => setUnread(r.data.unread)).catch(() => {});
  useEffect(() => { refresh(); }, [loc.pathname]);                       // refresh on every page change
  useEffect(() => {
    const timer = setInterval(refresh, 30000);                           // and every 30 s
    window.addEventListener('notifications-changed', refresh);           // and right after marking read
    return () => { clearInterval(timer); window.removeEventListener('notifications-changed', refresh); };
  }, []);
  return (
    <div className="app">
      <aside>
        <div className="logo">🛡️ InsureAI</div>
        <NavLink to="/" end>Dashboard</NavLink>
        {!staff && <><NavLink to="/policies">My policies</NavLink><NavLink to="/claims/new">File a claim</NavLink></>}
        <NavLink to="/claims" end>{staff ? 'All claims' : 'My claims'}</NavLink>
        <NavLink to="/notifications">Notifications {unread > 0 && <span className="dot">{unread}</span>}</NavLink>
        <div className="spacer" />
        <div className="muted small">{user.email} ({user.role})</div>
        <button className="link" onClick={logout}>Sign out</button>
      </aside>
      <main><Outlet /></main>
    </div>
  );
}

export default function App() {
  const { user, ready } = useAuth();
  if (!ready) return <Loading />;
  if (!user) return <Routes><Route path="/register" element={<Auth register />} /><Route path="*" element={<Auth />} /></Routes>;
  return (
    <Routes><Route element={<Layout />}>
      <Route index element={<Dashboard />} /><Route path="policies" element={<Policies />} />
      <Route path="claims" element={<ClaimList />} /><Route path="claims/new" element={<NewClaim />} /><Route path="claims/:id" element={<ClaimDetail />} />
      <Route path="notifications" element={<Notifications />} /><Route path="*" element={<Navigate to="/" />} />
    </Route></Routes>
  );
}
