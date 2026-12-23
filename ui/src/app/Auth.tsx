/* Unlocking, creating the master password, and using the recovery code. */
import { demoUnlocked } from './tour';
import { useEffect, useId, useRef, useState } from 'react';
import { api } from '../api/client';
import { S, useApp } from '../lib/state';
import { copy, modal } from '../ui/overlay';
import { Small } from '../ui/bits';
import { startApp } from './session';
import { themeIcon } from './theme';
import { BrandName } from './Shell';
import { afterRestore, BackupFile, backupName, RestoreForm } from '../dialogs/backups';
import { fmtWhen, type Row } from '../lib/util';

interface AuthField { k: string; label: string; type?: string; ac?: string; inputmode?: React.HTMLAttributes<HTMLInputElement>['inputMode']; ph?: string; optional?: boolean }

function AuthForm({ fields, submitLabel, onSubmit, footer }: { fields: AuthField[]; submitLabel: string; onSubmit: (v: Record<string, string>) => Promise<void>; footer: React.ReactNode }) {
  const [vals, setVals] = useState<Record<string, string>>({});
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);
  const first = useRef<HTMLInputElement>(null);
  const id = useId();
  useEffect(() => { setTimeout(() => first.current?.focus(), 0); }, []);
  return (
    <form onSubmit={async e => {
      e.preventDefault();
      setErr('');
      setBusy(true);
      try { await onSubmit(vals); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
    }}>
      {fields.map((f, i) => (
        <div key={f.k} className="field"><label htmlFor={id + f.k}>{f.label}</label>
          <input id={id + f.k} ref={i === 0 ? first : undefined} type={f.type || (show ? 'text' : 'password')} autoComplete={f.ac || 'off'} required={!f.optional}
            inputMode={f.inputmode} placeholder={f.ph} value={vals[f.k] || ''} onChange={e => { setErr(''); setVals(v => ({ ...v, [f.k]: e.target.value })); }} />
        </div>
      ))}
      {fields.some(f => !f.type) ? <label className="check auth-show"><input type="checkbox" checked={show} onChange={e => setShow(e.target.checked)} /><span>Show password</span></label> : null}
      <div className="form-error" role="alert">{err}</div>
      <button className="primary block" type="submit" disabled={busy}>{submitLabel}</button>
      {footer}
    </form>
  );
}

export function showRecoveryCode(code: string, then?: () => void, extra?: string) {
  function Body({ close }: { close: () => void }) {
    const [ok, setOk] = useState(false);
    return (
      <div>
        <p>This is the only way back in if you forget your master password. Store it somewhere safe and offline. It will not be shown again.</p>
        {extra ? <p className="warn-text">{extra}</p> : null}
        <div className="recovery"><code>{code}</code><Small label="Copy" onClick={() => copy(code, 'Recovery code')} /></div>
        <label className="check"><input type="checkbox" checked={ok} onChange={e => setOk(e.target.checked)} /><span>I have saved my recovery code</span></label>
        <div className="actions"><button className="primary" type="button" disabled={!ok} onClick={() => { close(); then?.(); }}>Continue</button></div>
      </div>
    );
  }
  modal('Save your recovery code', m => <Body close={() => m.close(true)} />, { noClose: true, beforeClose: () => false });
}

/* A new computer, or a database that was damaged: bring a backup in instead of starting empty. */
function FirstRestore({ onRecover, footer }: { onRecover: () => void; footer: React.ReactNode }) {
  const [list, setList] = useState<Row[]>([]);
  const [b, setB] = useState<Row | null>(null);
  const damaged = S.auth?.damaged as string | null;
  useEffect(() => { api('GET', '/backups').then(r => setList(r.backups || [])).catch(() => { /* a file still works */ }); }, []);
  if (b) return <RestoreForm key={b.id} b={b} first onCancel={() => setB(null)} onDone={r => { if (r.recover) onRecover(); else afterRestore(r, !list.some(x => x.id === b.id)); }} />;
  return <div>
    {damaged ? <p className="warn-text" role="alert">HaRM’s database was damaged and couldn’t be opened. Nothing was deleted: it’s kept in the data folder as <span className="mono">{damaged}</span>. {list.length ? 'Your newest backup is below.' : 'Restore a backup if you have one.'}</p>
      : <p>Bring back your devices, logins and settings from a HaRM backup: a file that ends in <span className="mono">.db</span>.</p>}
    {list.length ? <><ul className="plain-list backup-list">{list.slice(0, 5).map((x, i) => <li key={x.id}><span><b>{fmtWhen(x.at)}</b>{backupName(x) ? ` · ${backupName(x)}` : ''}</span>
      <Small label="Restore…" cls={i ? '' : 'primary'} onClick={() => setB(x)} /></li>)}</ul></> : null}
    <BackupFile label={list.length ? 'Choose another file…' : 'Choose a backup file…'} cls={`block${list.length ? '' : ' primary'}`} onPick={setB} />
    {list.length || damaged ? null : <p className="muted small">HaRM keeps its backups in the <span className="mono">backups</span> folder of its data folder, and on the second place if you chose one.</p>}
    {footer}
  </div>;
}

export function AuthScreen() {
  const msg = useApp(s => s.authMsg);
  const [mode, setMode] = useState<'loading' | 'login' | 'setup' | 'recover' | 'restore'>('loading');
  const [err, setErr] = useState('');
  useEffect(() => {
    api('GET', '/auth/status').then(st => {
      S.auth = st;
      setMode(S.authMode || (st.setup ? 'login' : st.damaged ? 'restore' : 'setup'));
      S.authMode = '';
    }).catch(e => setErr(e.message));
  }, []);
  const link = (label: string, to: 'login' | 'recover' | 'setup' | 'restore') =>
    <p className="small center"><a href="#" onClick={e => { e.preventDefault(); setMode(to); }}>{label}</a></p>;
  let body: React.ReactNode = err ? <div className="form-error">{err}</div> : null;
  if (mode === 'setup') body = <AuthForm key="setup" submitLabel="Create vault" fields={[
    { k: 'pw', label: 'Create a master password (10+ characters)', ac: 'new-password' },
    { k: 'pw2', label: 'Confirm master password', ac: 'new-password' },
  ]} onSubmit={async v => {
    if (v.pw !== v.pw2) throw new Error('Passwords do not match');
    const r = await api('POST', '/auth/setup', { password: v.pw });
    showRecoveryCode(r.recovery_code, () => { location.hash = '#/setup'; startApp(); });
  }} footer={<><p className="muted small">Your master password encrypts every stored login. It is never stored and cannot be recovered without the recovery code shown next.</p>
    {S.auth?.demo ? null : link('Used HaRM before? Restore a backup', 'restore')}</>} />;
  if (mode === 'restore') body = <FirstRestore onRecover={() => setMode('recover')} footer={link(S.auth?.damaged ? 'Start over with an empty HaRM' : 'Back to a new HaRM', 'setup')} />;
  if (mode === 'login') {
    const fields: AuthField[] = [{ k: 'password', label: 'Master password', ac: 'current-password' }];
    if (S.auth?.totp_enabled) fields.push({ k: 'totp', label: '2FA code', type: 'text', ac: 'one-time-code', inputmode: 'numeric', ph: '123456' });
    body = <AuthForm key="login" submitLabel="Unlock" fields={fields} onSubmit={async v => { await api('POST', '/auth/login', v); await startApp(); demoUnlocked(); }}
      footer={link('Forgot your password? Use the recovery code', 'recover')} />;
  }
  if (mode === 'recover') body = <AuthForm key="recover" submitLabel="Reset password" fields={[
    { k: 'recovery_code', label: 'Recovery code', type: 'text', ph: 'XXXXX-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX' },
    { k: 'new_password', label: 'New master password', ac: 'new-password' },
    { k: 'pw2', label: 'Confirm new password', ac: 'new-password' },
  ]} onSubmit={async v => {
    if (v.new_password !== v.pw2) throw new Error('Passwords do not match');
    const r = await api('POST', '/auth/recover', { recovery_code: v.recovery_code, new_password: v.new_password });
    showRecoveryCode(r.recovery_code, startApp, 'Your old recovery code no longer works, and 2FA has been turned off.');
  }} footer={link('Back to unlock', 'login')} />;
  return (
    <div className="auth-wrap"><div className="auth-card">
      <div className="brand big"><img className="brand-icon" src={themeIcon()} alt="" />
        <div><BrandName /><div className="brand-sub">{S.auth?.site_name || 'Hardware & Rack Manager'}</div></div></div>
      {msg ? <div className="notice">{msg}</div> : null}
      <div id="auth-body">{body}</div>
    </div></div>
  );
}
