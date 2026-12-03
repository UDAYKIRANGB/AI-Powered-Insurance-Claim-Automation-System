import { useEffect, useState } from 'react';
import api from './api';

export const fmt = n => '₹' + Number(n || 0).toLocaleString('en-IN');
export const date = d => (d ? new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
const COLORS = { approved: 'green', settled: 'green', low: 'green', minor: 'green', active: 'green', rejected: 'red', high: 'red', severe: 'red',
  total_loss: 'red', expired: 'red', human_review: 'amber', medium: 'amber', moderate: 'amber', additional_info: 'amber', ai_review: 'purple', payout_initiated: 'blue' };
export const Badge = ({ v }) => (v ? <span className={`badge ${COLORS[v] || 'gray'}`}>{String(v).replace(/_/g, ' ')}</span> : null);
export const Msg = ({ kind = 'err', children }) => (children ? <div className={`msg ${kind}`}>{children}</div> : null);
export const Loading = () => <p className="muted">Loading…</p>;
export const Stat = ({ l, v }) => <div className="card stat"><div className="muted">{l}</div><div className="big">{v}</div></div>;

export function useGet(url, deps = []) {
  const [data, setData] = useState(null);
  useEffect(() => { api.get(url).then(r => setData(r.data)); }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return data;
}
