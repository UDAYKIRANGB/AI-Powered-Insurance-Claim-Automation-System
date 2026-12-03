import axios from 'axios';

const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || '/api' });

api.interceptors.request.use(c => {
  const t = localStorage.getItem('access');
  if (t) c.headers.Authorization = `Bearer ${t}`;
  return c;
});

let refreshing = null;   // one refresh at a time, shared by parallel requests
api.interceptors.response.use(r => r, async err => {
  const orig = err.config;
  if (err.response?.status === 401 && !orig._retry && localStorage.getItem('refresh')) {
    orig._retry = true;
    refreshing ||= axios.post(`${api.defaults.baseURL}/auth/token/refresh/`, { refresh: localStorage.getItem('refresh') })
      .then(r => { localStorage.setItem('access', r.data.access); if (r.data.refresh) localStorage.setItem('refresh', r.data.refresh); })
      .finally(() => { refreshing = null; });
    try { await refreshing; return api(orig); } catch { localStorage.clear(); location.href = '/login'; }
  }
  return Promise.reject(err);
});

// Turns DRF error payloads into one readable line.
export const errText = e => {
  const d = e.response?.data;
  if (!d) return e.message;
  if (typeof d === 'string') return d;
  return Object.entries(d).map(([k, v]) => `${k}: ${[].concat(v).join(' ')}`).join(' | ');
};
export default api;
