import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../api';
import { useAuth } from '../auth';
import { Badge, Loading, Stat, date, fmt, useGet } from '../ui';
import { ClaimTable } from './Claims';

export function Dashboard() {
  const { user } = useAuth();
  return user.role === 'policyholder' ? <UserHome user={user} /> : <StaffHome />;
}

function UserHome({ user }) {
  const s = useGet('/user/dashboard/');
  const c = useGet('/claims/');
  if (!s || !c) return <Loading />;
  return (<>
    <div className="head"><h1>Hello, {user.first_name || user.email} 👋</h1><Link className="btn" to="/claims/new">+ File a claim</Link></div>
    <div className="stats"><Stat l="Active policies" v={s.active_policies} /><Stat l="Total claims" v={s.total_claims} /><Stat l="Pending" v={s.pending_claims} /><Stat l="Approved / paid" v={fmt(s.total_approved)} /></div>
    <h2>Recent claims</h2><ClaimTable rows={c.results.slice(0, 5)} />
  </>);
}

function StaffHome() {
  const s = useGet('/admin/dashboard/');
  const q = useGet('/claims/queue/');
  if (!s || !q) return <Loading />;
  return (<>
    <h1>Adjuster dashboard</h1>
    <div className="stats"><Stat l="Total claims" v={s.total_claims} /><Stat l="Pending review" v={s.pending_review} /><Stat l="SLA breached" v={s.sla_breached} /><Stat l="Auto-approved today" v={s.auto_approved_today} /></div>
    <h2>Review queue (most urgent first)</h2><ClaimTable rows={q.results} staff />
  </>);
}

export function Policies() {
  const p = useGet('/policies/');
  if (!p) return <Loading />;
  return (<>
    <h1>My policies</h1>
    {!p.length && <p className="muted">No policies yet. Policies are issued by the insurer — create one in the Django admin for testing.</p>}
    <div className="grid">{p.map(x => (
      <div className="card" key={x.id}>
        <div className="head"><b>{x.vehicle_details ? `${x.vehicle_details.make} ${x.vehicle_details.model}` : x.property_details?.address || x.policy_number}</b><Badge v={x.status} /></div>
        <p className="muted">{x.policy_number} · {x.insurance_line.replace('_', ' ')}</p>
        <p>Cover {fmt(x.idv || x.sum_insured)} · Premium {fmt(x.premium_amount)}</p>
        <p className="muted">{date(x.start_date)} → {date(x.end_date)} ({x.days_remaining} days left)</p>
      </div>))}</div>
  </>);
}

export function Notifications() {
  const [rows, setRows] = useState(null);
  const load = () => api.get('/notifications/').then(r => setRows(r.data.results));
  useEffect(() => { load(); }, []);
  const changed = () => window.dispatchEvent(new Event('notifications-changed'));
  const readAll = async () => { await api.post('/notifications/read-all/'); await load(); changed(); };
  const readOne = async n => {
    if (n.is_read) return;
    await api.post(`/notifications/${n.id}/read/`);
    setRows(rs => rs.map(x => (x.id === n.id ? { ...x, is_read: true } : x)));
    changed();
  };
  if (!rows) return <Loading />;
  return (<>
    <div className="head"><h1>Notifications</h1><button className="link" onClick={readAll}>Mark all read</button></div>
    {!rows.length && <p className="muted">Nothing yet.</p>}
    {rows.map(n => (
      <div key={n.id} className={`card note ${n.is_read ? '' : 'unread'}`} onClick={() => readOne(n)} style={{ cursor: 'pointer' }}>
        <b>{n.title}</b> {n.claim && <Link to={`/claims/${n.claim}`}>{n.claim_number}</Link>}
        <div>{n.body}</div><div className="muted small">{new Date(n.created_at).toLocaleString('en-IN')}</div>
      </div>))}
  </>);
}
