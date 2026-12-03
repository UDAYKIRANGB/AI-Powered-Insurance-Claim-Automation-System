import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import api, { errText } from '../api';
import { useAuth } from '../auth';
import { Badge, Loading, Msg, date, fmt, useGet } from '../ui';

const VEHICLE = ['accident', 'theft', 'fire', 'natural_disaster', 'vandalism', 'own_damage', 'third_party', 'hit_and_run'];
const INCIDENTS = {
  vehicle_2w: VEHICLE, vehicle_4w: VEHICLE, vehicle_com: ['accident', 'theft', 'fire', 'natural_disaster', 'cargo_damage', 'third_party', 'overturning'],
  health: ['hospitalization', 'surgery', 'day_care', 'critical_illness', 'accident_injury', 'maternity', 'dental'],
  home: ['fire', 'flood', 'earthquake', 'burglary', 'accidental_damage', 'structural_damage', 'public_liability', 'natural_disaster'],
};
const DOCS = {
  vehicle: ['damage_photo', 'rc_copy', 'dl_copy', 'police_report', 'repair_estimate'],
  health: ['bills', 'discharge_summary', 'prescription', 'lab_report'],
  home: ['property_photo', 'police_report', 'fire_report', 'ownership_proof', 'repair_estimate'],
};
const label = s => s.replace(/_/g, ' ');

export function ClaimTable({ rows, staff }) {
  if (!rows.length) return <p className="muted">No claims yet.</p>;
  return (
    <table><thead><tr><th>Claim</th><th>Line</th><th>Incident</th><th>Claimed</th>{staff && <th>Fraud risk</th>}<th>Status</th></tr></thead><tbody>
      {rows.map(c => (
        <tr key={c.id}><td><Link to={`/claims/${c.id}`}>{c.claim_number}</Link></td><td>{label(c.insurance_line)}</td>
          <td>{label(c.incident_type)} · {date(c.incident_date)}</td><td>{fmt(c.claimed_amount)}</td>
          {staff && <td><Badge v={c.ai_fraud_risk} /></td>}<td><Badge v={c.status} /></td></tr>))}
    </tbody></table>
  );
}

export function ClaimList() {
  const { user } = useAuth();
  const staff = user.role !== 'policyholder';
  const [status, setStatus] = useState('');
  const [q, setQ] = useState('');
  const d = useGet(`/claims/?${new URLSearchParams({ ...(status && { status }), ...(q && { search: q }) })}`, [status, q]);
  return (<>
    <div className="head"><h1>{staff ? 'All claims' : 'My claims'}</h1>{!staff && <Link className="btn" to="/claims/new">+ File a claim</Link>}</div>
    <div className="row">
      <input placeholder="Search claim # / location" value={q} onChange={e => setQ(e.target.value)} />
      <select value={status} onChange={e => setStatus(e.target.value)}><option value="">All statuses</option>
        {['draft', 'ai_review', 'human_review', 'additional_info', 'approved', 'rejected', 'settled', 'withdrawn'].map(s => <option key={s} value={s}>{label(s)}</option>)}</select>
    </div>
    {d ? <ClaimTable rows={d.results} staff={staff} /> : <Loading />}
  </>);
}

export function NewClaim() {
  const nav = useNavigate();
  const policies = useGet('/policies/?status=active');
  const [step, setStep] = useState(0);
  const [claim, setClaim] = useState(null);
  const [f, setF] = useState({ policy: '', incident_type: '', incident_date: '', incident_time: '', incident_location: '', incident_description: '', police_report_number: '', claimed_amount: '', patient_name: '', hospital_name: '' });
  const [docs, setDocs] = useState([]);
  const [docType, setDocType] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const set = k => e => setF({ ...f, [k]: e.target.value });
  const line = policies?.find(p => p.id === f.policy)?.insurance_line;
  const docTypes = DOCS[line === 'health' ? 'health' : line === 'home' ? 'home' : 'vehicle'];
  const photoOnly = docType === 'damage_photo' || docType === 'property_photo';      // photos must be images, documents may also be PDFs

  async function saveDraft(e) {
    e.preventDefault(); setBusy(true); setErr('');
    const body = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ''));
    try {
      if (claim) { delete body.policy; setClaim((await api.patch(`/claims/${claim.id}/`, body)).data); }
      else setClaim((await api.post('/claims/', body)).data);
      setDocType(docTypes[0]); setStep(1);
    } catch (x) { setErr(errText(x)); }
    setBusy(false);
  }
  async function upload(file) {
    if (!file) return;
    setBusy(true); setErr('');
    const fd = new FormData(); fd.append('file', file); fd.append('doc_type', docType);
    try { const r = await api.post(`/claims/${claim.id}/documents/`, fd); setDocs(d => [...d, r.data]); } catch (x) { setErr(errText(x)); }
    setBusy(false);
  }
  async function remove(id) { await api.delete(`/documents/${id}/`); setDocs(d => d.filter(x => x.id !== id)); }
  async function submit() {
    setBusy(true); setErr('');
    try { await api.post(`/claims/${claim.id}/submit/`); nav(`/claims/${claim.id}`); } catch (x) { setErr(errText(x)); }
    setBusy(false);
  }

  if (!policies) return <Loading />;
  if (!policies.length) return <><h1>File a claim</h1><p className="muted">You have no active policy. Create one in the Django admin first.</p></>;
  const today = new Date().toISOString().slice(0, 10);
  return (<>
    <h1>File a claim</h1>
    <div className="steps">{['Incident', 'Evidence', 'Review & submit'].map((s, i) => <span key={s} className={i === step ? 'on' : i < step ? 'done' : ''}>{i + 1}. {s}</span>)}</div>
    <Msg>{err}</Msg>
    {step === 0 && (
      <form className="card" onSubmit={saveDraft}>
        <label>Policy<select value={f.policy} onChange={e => setF({ ...f, policy: e.target.value, incident_type: '' })} required disabled={!!claim}>
          <option value="">Select a policy…</option>
          {policies.map(p => <option key={p.id} value={p.id}>{p.policy_number} — {p.vehicle_details ? `${p.vehicle_details.make} ${p.vehicle_details.model}` : label(p.insurance_line)}</option>)}</select></label>
        <label>Incident type<select value={f.incident_type} onChange={set('incident_type')} required>
          <option value="">Select…</option>{(INCIDENTS[line] || []).map(t => <option key={t} value={t}>{label(t)}</option>)}</select></label>
        <div className="row"><label>Date<input type="date" max={today} value={f.incident_date} onChange={set('incident_date')} required /></label>
          <label>Time<input type="time" value={f.incident_time} onChange={set('incident_time')} /></label></div>
        <label>Location<input value={f.incident_location} onChange={set('incident_location')} required /></label>
        {line === 'health' && <div className="row"><label>Patient name<input value={f.patient_name} onChange={set('patient_name')} /></label><label>Hospital<input value={f.hospital_name} onChange={set('hospital_name')} /></label></div>}
        <label>What happened? (min 20 characters)<textarea value={f.incident_description} onChange={set('incident_description')} required /></label>
        <div className="row"><label>FIR / report number (if any)<input value={f.police_report_number} onChange={set('police_report_number')} /></label>
          <label>Amount claimed (₹)<input type="number" min="1" step="0.01" value={f.claimed_amount} onChange={set('claimed_amount')} required /></label></div>
        <button disabled={busy}>{busy ? 'Saving…' : 'Save & continue'}</button>
      </form>)}
    {step === 1 && (
      <div className="card">
        <p className="muted">{photoOnly ? 'JPG, PNG or WEBP images up to 10 MB (PDF is not accepted for photos).' : 'JPG, PNG, WEBP or PDF up to 10 MB.'} {line === 'health' ? 'Upload at least a hospital bill or discharge summary.' : 'Upload at least one damage / property photo.'}</p>
        <div className="row"><select value={docType} onChange={e => setDocType(e.target.value)}>{docTypes.map(t => <option key={t} value={t}>{label(t)}</option>)}</select>
          <input type="file" accept={photoOnly ? '.jpg,.jpeg,.png,.webp' : '.jpg,.jpeg,.png,.webp,.pdf'} disabled={busy} onChange={e => { upload(e.target.files[0]); e.target.value = ''; }} /></div>
        {docs.map(d => <div className="kv" key={d.id}><span>{d.file_name} <Badge v={d.doc_type} /></span><button className="link" onClick={() => remove(d.id)}>remove</button></div>)}
        <div className="row"><button className="ghost" onClick={() => setStep(0)}>← Back</button><button disabled={!docs.length} onClick={() => setStep(2)}>Continue →</button></div>
      </div>)}
    {step === 2 && (
      <div className="card">
        <p>{label(f.incident_type)} on {date(f.incident_date)} · {fmt(f.claimed_amount)} · {docs.length} document(s)</p>
        <Msg kind="warn">By submitting you confirm the information is accurate. False claims may lead to policy cancellation.</Msg>
        <div className="row"><button className="ghost" onClick={() => setStep(1)}>← Back</button><button disabled={busy} onClick={submit}>{busy ? 'Submitting…' : 'Submit claim'}</button></div>
      </div>)}
  </>);
}

const Row = ({ k, children }) => <div className="kv"><span className="muted">{k}</span><span>{children}</span></div>;

function AnalysedBy({ dmg }) {
  if (!dmg?.source) return null;
  const engine = dmg.source === 'rule_based' ? 'Rule-based fallback'
    : `${dmg.source === 'gemini_vision' ? 'Gemini' : 'OpenAI'} vision${dmg.model_used ? ` (${dmg.model_used})` : ''}`;
  return (<>
    <Row k="Analysed by">{engine}</Row>
    {dmg.source === 'rule_based' && dmg.fallback_reason && <Msg kind="warn">AI vision unavailable: {dmg.fallback_reason}</Msg>}
  </>);
}

export function ClaimDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const staff = user.role !== 'policyholder';
  const [c, setC] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.get(`/claims/${id}/`).then(r => setC(r.data)).catch(x => setErr(errText(x))); }, [id]);
  const act = async (path, body) => {
    setErr('');
    try { setC((await api.post(`/claims/${id}/${path}/`, body)).data); } catch (x) { setErr(errText(x)); }
  };
  if (!c) return err ? <Msg>{err}</Msg> : <Loading />;
  const mine = c.claimant === user.id;
  return (<>
    <div className="head"><h1>{c.claim_number}</h1><Badge v={c.status} /></div>
    <Msg>{err}</Msg>
    <div className="grid">
      <div className="card">
        <Row k="Line">{label(c.insurance_line)}</Row><Row k="Incident">{label(c.incident_type)} · {date(c.incident_date)}</Row>
        <Row k="Location">{c.incident_location}</Row><Row k="FIR">{c.police_report_number || '—'}</Row>
        <Row k="Claimed">{fmt(c.claimed_amount)}</Row>{c.approved_amount && <Row k="Approved">{fmt(c.approved_amount)}</Row>}
        {c.payout && <Row k="Payout"><Badge v={c.payout.status} /> {c.payout.transaction_id}</Row>}
        {c.rejection_reason && <Row k="Rejection reason">{c.rejection_reason}</Row>}
        <p className="muted">{c.incident_description}</p>
        {c.report_url && <a href={c.report_url} target="_blank" rel="noreferrer">Download decision report (PDF)</a>}
      </div>
      {staff && c.ai_processed_at && (
        <div className="card"><h2>AI analysis</h2>
          <Row k="Severity">{c.ai_severity ? <Badge v={c.ai_severity} /> : '—'}</Row><Row k="Confidence">{c.ai_severity ? `${Math.round(c.ai_confidence_score * 100)}%` : '—'}</Row>
          <Row k="Estimate">{c.ai_estimated_cost ? fmt(c.ai_estimated_cost) : '—'}</Row><Row k="Fraud risk"><Badge v={c.ai_fraud_risk} /> {c.ai_fraud_score}/100</Row>
          <AnalysedBy dmg={c.ai_analysis_raw?.damage} />
          {c.ai_fraud_flags.map(f => <Msg key={f} kind="warn">⚠ {f}</Msg>)}
          {c.ai_analysis_raw?.summary && <p className="muted small">{c.ai_analysis_raw.summary}</p>}
          <div className="muted small">{c.ai_damaged_parts.map(label).join(' · ')}</div>
        </div>)}
    </div>
    <h2>Documents</h2>
    <div className="card">{!c.documents.length && <span className="muted">None</span>}
      {c.documents.map(d => (
        <div className="kv" key={d.id}><a href={d.url} target="_blank" rel="noreferrer">{d.file_name}</a>
          <span><Badge v={d.doc_type} /> {d.ai_analysis?.extracted && <span className="muted small">OCR {d.ai_analysis.confidence}% · {Object.keys(d.ai_analysis.extracted).length} fields</span>}</span></div>))}
    </div>
    {mine && ['draft', 'additional_info'].includes(c.status) && <button onClick={() => act('submit')}>Submit for review</button>}{' '}
    {mine && ['draft', 'ai_review', 'human_review', 'additional_info'].includes(c.status) && <button className="ghost" onClick={() => window.confirm('Withdraw this claim?') && act('withdraw')}>Withdraw</button>}
    {mine && ['approved', 'payout_initiated'].includes(c.status) && <BankForm id={id} last4={c.payout_account_last4} />}
    {staff && c.status === 'human_review' && <ReviewForm c={c} act={act} />}
    <h2>Timeline</h2>
    <ul className="timeline">{c.status_history.map(h => (
      <li key={h.id}><b>{label(h.to_status)}</b> <span className="muted">{new Date(h.changed_at).toLocaleString('en-IN')} · {h.changed_by_name}</span>
        {h.notes && <div className="muted small">{h.notes}</div>}</li>))}</ul>
  </>);
}

function BankForm({ id, last4 }) {
  const [f, setF] = useState({ account_holder: '', account_number: '', ifsc: '' });
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const set = k => e => setF({ ...f, [k]: e.target.value });
  const save = async e => {
    e.preventDefault(); setErr('');
    try { const r = await api.post(`/claims/${id}/bank-details/`, f); setMsg(`Saved account ending ${r.data.account_last4}`); } catch (x) { setErr(errText(x)); }
  };
  return (
    <form className="card" onSubmit={save}><h2>Payout bank details</h2>{last4 && <p className="muted">On file: ••••{last4}</p>}
      <Msg>{err}</Msg><Msg kind="ok">{msg}</Msg>
      <input placeholder="Account holder name" value={f.account_holder} onChange={set('account_holder')} required />
      <input placeholder="Account number" value={f.account_number} onChange={set('account_number')} required />
      <input placeholder="IFSC (e.g. HDFC0001234)" value={f.ifsc} onChange={set('ifsc')} required /><button>Save</button></form>
  );
}

function ReviewForm({ c, act }) {
  const suggested = Math.min(Number(c.ai_estimated_cost) || Infinity, Number(c.claimed_amount) || Infinity);   // never suggest more than was claimed
  const [rv, setRv] = useState({ action: 'approve', approved_amount: Number(c.ai_estimated_cost) && Number.isFinite(suggested) ? suggested : '', notes: '', rejection_reason: '' });
  const set = k => e => setRv({ ...rv, [k]: e.target.value });
  const est = Number(c.ai_estimated_cost) || 0;
  const over = rv.action === 'approve' && est > 0 && Number(rv.approved_amount) > est * 1.5;
  const go = e => {
    e.preventDefault();
    const b = { action: rv.action, notes: rv.notes };
    if (rv.action === 'approve') b.approved_amount = rv.approved_amount;
    if (rv.action === 'reject') b.rejection_reason = rv.rejection_reason;
    act('review', b);
  };
  return (
    <form className="card" onSubmit={go}><h2>Review claim</h2>
      <select value={rv.action} onChange={set('action')}><option value="approve">Approve</option><option value="reject">Reject</option><option value="request_info">Request more info</option></select>
      {rv.action === 'approve' && <p className="muted small">Claimed {fmt(c.claimed_amount)} · AI estimate {est ? fmt(est) : 'not available'} · you cannot approve more than the claimed amount</p>}
      {rv.action === 'approve' && <input type="number" step="0.01" max={c.claimed_amount} placeholder="Approved amount (₹)" value={rv.approved_amount} onChange={set('approved_amount')} required />}
      {over && <Msg kind="warn">Approved amount is {Math.round((rv.approved_amount / est - 1) * 100)}% above the AI estimate ({fmt(est)}). A justification is required.</Msg>}
      {rv.action === 'reject' && <textarea placeholder="Rejection reason" value={rv.rejection_reason} onChange={set('rejection_reason')} required />}
      <textarea placeholder={rv.action === 'request_info' ? 'Message to the claimant (shown to them)' : over ? 'Justification (required, not shown to the claimant)' : 'Internal notes (not shown to the claimant)'} value={rv.notes} onChange={set('notes')} required={over} /><button>Submit decision</button></form>
  );
}