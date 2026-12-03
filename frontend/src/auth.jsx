import { createContext, useContext, useEffect, useState } from 'react';
import api from './api';

const Ctx = createContext(null);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!localStorage.getItem('access')) { setReady(true); return; }
    api.get('/user/profile/').then(r => setUser(r.data)).catch(() => localStorage.clear()).finally(() => setReady(true));
  }, []);
  const save = d => { localStorage.setItem('access', d.tokens.access); localStorage.setItem('refresh', d.tokens.refresh); setUser(d.user); };
  const login = async (email, password) => save((await api.post('/auth/login/', { email, password })).data);
  const register = async body => save((await api.post('/auth/register/', body)).data);
  const logout = async () => {
    try { await api.post('/auth/logout/', { refresh: localStorage.getItem('refresh') }); } catch { /* token already invalid */ }
    localStorage.clear(); setUser(null);
  };
  return <Ctx.Provider value={{ user, ready, login, register, logout }}>{children}</Ctx.Provider>;
}
