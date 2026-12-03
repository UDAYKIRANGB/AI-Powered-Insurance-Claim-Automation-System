import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth';
import { errText } from '../api';
import { Msg } from '../ui';

export default function Auth({ register }) {
  const { login, register: reg } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ email: '', password: '', first_name: '', last_name: '', phone: '', password_confirm: '' });
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const set = k => e => setF({ ...f, [k]: e.target.value });
  const submit = async e => {
    e.preventDefault(); setBusy(true); setErr('');
    try { if (register) await reg(f); else await login(f.email, f.password); nav('/'); }
    catch (x) { setErr(x.response?.data?.error || errText(x)); }
    setBusy(false);
  };
  return (
    <div className="auth"><form className="card" onSubmit={submit}>
      <h1>🛡️ InsureAI</h1><p className="muted">{register ? 'Create your account' : 'Sign in to your account'}</p>
      <Msg>{err}</Msg>
      {register && <div className="row"><input placeholder="First name" value={f.first_name} onChange={set('first_name')} required /><input placeholder="Last name" value={f.last_name} onChange={set('last_name')} required /></div>}
      <input type="email" placeholder="Email" value={f.email} onChange={set('email')} required />
      {register && <input placeholder="Phone (optional)" value={f.phone} onChange={set('phone')} />}
      <input type="password" placeholder="Password" value={f.password} onChange={set('password')} required />
      {register && <input type="password" placeholder="Confirm password" value={f.password_confirm} onChange={set('password_confirm')} required />}
      <button disabled={busy}>{busy ? 'Please wait…' : register ? 'Create account' : 'Sign in'}</button>
      <p className="muted">{register ? <>Have an account? <Link to="/login">Sign in</Link></> : <>New here? <Link to="/register">Register</Link></>}</p>
    </form></div>
  );
}
