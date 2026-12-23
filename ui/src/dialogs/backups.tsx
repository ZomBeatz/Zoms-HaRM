/* HaRM's own backups (harm/backups.py): the list in Settings, the second place, and restoring one,
   from Settings or from the first screen of a HaRM that isn't set up yet. The server only restores a
   backup that its master password (or recovery code) opens, and saves how HaRM was before first. */
import { useEffect, useId, useRef, useState } from 'react';
import { api, GET, UNREACHABLE } from '../api/client';
import { S, useApp } from '../lib/state';
import { fmtWhen, plural, timeAgo, type Row } from '../lib/util';
import { closeAllModals, modal, toast, type ModalCtl } from '../ui/overlay';
import { A, Btn, Card, Small, Spinner, type Kid } from '../ui/bits';
import { formDialog } from '../ui/form';
import { showAuth, startApp } from '../app/session';

const size = (n: number) => `${(n / 1e6).toFixed(1)} MB`;
/* "Before an update", for the backups HaRM makes besides the daily ones. */
const KINDS: Record<string, string> = { update: 'Before an update', undo: 'Before a restore' };
export const backupName = (b: Row) => KINDS[b.kind] || (b.kind === 'other' ? b.name : '');

/* What a backup holds. Parts of HaRM that are empty in both are left out. */
const THINGS: [string, string][] = [['devices', 'Devices'], ['credentials', 'Logins'], ['components', 'Parts'], ['racks', 'Racks and holders'],
  ['locations', 'Locations'], ['networks', 'Networks'], ['services', 'Services'], ['notes', 'Notes and tasks']];
export function compareRows(then: Record<string, number>, now?: Record<string, number>) {
  return THINGS.map(([k, label]) => ({ k, label, then: then[k] || 0, now: now?.[k] || 0 })).filter(r => r.then || r.now);
}

/* ---------- choosing a file */

async function upload(file: File): Promise<Row> {
  let r: Response;
  try {
    r = await fetch('/api/backups/upload', { method: 'POST', credentials: 'same-origin', body: file, headers: { 'X-HaRM': '1', 'Content-Type': 'application/octet-stream' } });
  } catch { throw new Error(UNREACHABLE()); }
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) showAuth('Your session ended. Please unlock again.');
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : r.statusText);
  return data;
}

export function BackupFile({ label, cls = '', onPick }: { label: Kid; cls?: string; onPick: (b: Row) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  return <>
    <input ref={input} type="file" hidden aria-label="Backup file" accept=".db,application/octet-stream,application/vnd.sqlite3,application/x-sqlite3"
      onChange={async e => {
        const f = e.target.files?.[0];
        e.target.value = '';  // the same file can be chosen again
        if (!f) return;
        setBusy(true);
        try { onPick(await upload(f)); } catch (x) { toast((x as Error).message, 'bad'); } finally { setBusy(false); }
      }} />
    <Btn label={busy ? <><Spinner /> Reading the file…</> : label} cls={cls} disabled={busy} onClick={() => input.current?.click()} />
  </>;
}

/* ---------- restoring */

export interface Restored { at: string | null; undo: string | null; recover: boolean; enter_again: string[] }

/* What's in one backup, its master password, and the button. `first`: HaRM isn't set up yet. */
export function RestoreForm({ b, first, onDone, onCancel }: { b: Row; first?: boolean; onDone: (r: Restored) => void; onCancel: () => void }) {
  const [info, setInfo] = useState<Row | null>(b.counts ? b : null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);
  const [byCode, setByCode] = useState(false);
  const [v, setV] = useState<Record<string, string>>({});
  const secret = useRef<HTMLInputElement>(null);
  const id = useId();
  useEffect(() => { if (!info) api('POST', '/backups/inspect', { id: b.id }).then(setInfo).catch(e => setErr(e.message)); }, []);
  useEffect(() => { if (info) secret.current?.focus(); }, [info, byCode]);
  if (!info) return err ? <div><div className="form-error" role="alert">{err}</div><div className="actions"><Btn label="Back" onClick={onCancel} /></div></div>
    : <p><Spinner /> {'Looking inside the backup…'}</p>;
  const rows = info.counts ? compareRows(info.counts, info.now) : [];
  const field = (k: string, label: string, extra: React.InputHTMLAttributes<HTMLInputElement> = {}, ref?: React.Ref<HTMLInputElement>) => <div className="field wide">
    <label htmlFor={id + k}>{label}</label>
    <input id={id + k} ref={ref} required value={v[k] || ''} onChange={e => { setErr(''); setV(x => ({ ...x, [k]: e.target.value })); }} {...extra} /></div>;
  return <form className="restore" onSubmit={async e => {
    e.preventDefault();
    setErr('');
    setBusy(true);
    try {
      onDone(await api('POST', '/backups/restore', { id: b.id, ...(byCode ? { recovery_code: v.code } : { password: v.password, totp: v.totp }) }));
    } catch (x) { setErr((x as Error).message); setBusy(false); }
  }}>
    <p>{first ? 'This backup is from ' : 'HaRM goes back to how it was on '}<b>{fmtWhen(info.at)}</b>{info.version ? ` (HaRM ${info.version})` : ''}.
      {first ? '' : ' Anything added or changed since then isn’t in it.'}</p>
    {rows.length ? <table className="restore-compare"><thead><tr><th /><th>In the backup</th>{first ? null : <th>In HaRM now</th>}</tr></thead>
      <tbody>{rows.map(r => <tr key={r.k}><td>{r.label}</td><td>{r.then}</td>{first ? null : <td>{r.now}</td>}</tr>)}</tbody></table> : null}
    {byCode ? field('code', 'Recovery code of this backup', { autoComplete: 'off', placeholder: 'XXXXX-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX' }, secret)
      : <>{field('password', 'Master password this backup was made with', { type: show ? 'text' : 'password', autoComplete: 'current-password' }, secret)}
        {info.totp ? field('totp', '2FA code', { inputMode: 'numeric', autoComplete: 'one-time-code', placeholder: '123456' }) : null}
        <label className="check"><input type="checkbox" checked={show} onChange={e => setShow(e.target.checked)} /><span>Show password</span></label></>}
    <p className="muted small">{byCode ? 'HaRM then asks you to choose a new master password with the same code.'
      : first ? 'The one you unlocked HaRM with on the day of the backup.' : 'Usually the one you use now. If you changed it since, use the one from before.'}
      {' '}<button type="button" className="link-btn" onClick={() => { setErr(''); setByCode(c => !c); }}>{byCode ? 'Use the master password' : 'Use the recovery code instead'}</button></p>
    {first ? null : <p>{'What’s in HaRM now is saved first, as a backup called '}<b>Before a restore</b>{', so you can go back. Other phones and tabs have to unlock again.'}</p>}
    <div className="form-error" role="alert">{err}</div>
    <div className="actions"><Btn label="Cancel" disabled={busy} onClick={onCancel} />
      <button type="submit" className="primary" disabled={busy}>{busy ? <><Spinner /> Restoring…</> : 'Restore this backup'}</button></div>
  </form>;
}

/* After restoring: sign in again on the restored data, and say what's left to do by hand. */
export async function afterRestore(r: Restored, first = false) {
  closeAllModals();
  S.hist.length = 0;
  Object.keys(S.tabs).forEach(k => delete S.tabs[k]);
  location.hash = '#/dashboard';  // the page that was open may be about something that isn't there any more
  if (r.recover) {
    S.authMode = 'recover';
    showAuth('The backup is restored. Choose a new master password with its recovery code.');
    return;
  }
  useApp.setState({ screen: 'boot' });
  try { await startApp(); } catch (e) { showAuth((e as Error).message); return; }
  const todo: Kid[] = [...r.enter_again.map(t => `${t}.`),
    ...(first ? [<>{'Phones and tablets: this HaRM has a certificate of its own, so set them up again in '}<A href="#/settings?s=phones">Settings &gt; Phones &amp; tablets</A>.</>] : [])];
  const m: ModalCtl = modal('Backup restored', <div>
    <p>{'HaRM is back to how it was'}{r.at ? <>{' on '}<b>{fmtWhen(r.at)}</b></> : null}.</p>
    {todo.length ? <><p>{'Some things aren’t in backups, so do these again:'}</p><ul>{todo.map((t, i) => <li key={i}>{t}</li>)}</ul></> : null}
    {r.undo ? <p className="muted">{'Not what you wanted? How HaRM was before is in the list of backups, as '}<b>Before a restore</b>.</p> : null}
    <div className="actions">{r.undo ? <Btn label="Undo…" onClick={() => { m.close(true); restoreDialog({ id: r.undo }); }} /> : null}
      <Btn label="Done" cls="primary" onClick={() => m.close(true)} /></div>
  </div>);
}

export function restoreDialog(b: Row) {
  modal('Restore a backup', m => <RestoreForm b={b} onCancel={() => m.close(true)} onDone={afterRestore} />);
}

/* ---------- the second place */

const TO_DISK = 'A NAS share or USB drive connected to the computer HaRM runs on. Leave it empty to stop copying. In Docker, mount the folder into the container first.';

export function chooseSecondPlace(c: Row, done: () => void) {
  formDialog({
    title: 'Copy backups to a second place', rec: { dir: c.dir || '', keep: String(c.keep || 14) },
    fields: [
      { k: 'dir', label: 'Folder on the HaRM computer', wide: true, raw: true, ph: S.caps.platform === 'windows' ? 'D:\\HaRM backups' : '/mnt/nas/harm-backups', help: TO_DISK },
      { k: 'keep', label: 'Keep', type: 'select', required: true, options: [7, 14, 30, 90].map(x => ({ value: String(x), label: `The last ${x} copies` })) },
    ],
    submit: v => api('POST', '/backup-copy', { dir: v.dir || '', keep: +v.keep }),
    onDone: async r => {
      if (!r.dir) { toast('Copying is off'); done(); return; }
      toast('Saved. Copying now…');
      const x = await api('POST', '/backup-copy/run', {}).catch(e => ({ ok: false, error: e.message }));
      toast(x.ok ? `Copied ${x.file}` : x.error, x.ok ? 'ok' : 'bad');
      done();
    },
  });
}

/* Home asks once, when there's something in HaRM to lose and every backup is on HaRM's own disk. */
export function SecondPlaceAsk({ ask, then }: { ask: boolean; then: () => void }) {
  const [answered, setAnswered] = useState(false);
  if (!ask || answered) return null;
  const no = async () => {
    try { await api('POST', '/settings/app', { backup_asked: true }); } catch (e) { toast((e as Error).message, 'bad'); return; }
    setAnswered(true);
    toast('Set it up any time in Settings > Data & backups');
  };
  return <div className="banner"><span><b>{'Protect your backups? '}</b>{'They’re all on the same computer as HaRM. A copy on a NAS share or USB drive is still there if its disk dies.'}</span>
    <Btn label="Choose a folder…" cls="sm primary" onClick={() => chooseSecondPlace({}, then)} />
    <Btn label="No thanks" cls="sm" onClick={no} /></div>;
}

/* ---------- Settings > Data & backups */

export function BackupCards({ app, save }: { app: Row; save: (c: Row) => Promise<void> }) {
  const [data, setData] = useState<Row | null>(null);
  const [err, setErr] = useState('');
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState('');
  // Loaded apart from the rest of the page: the second place may be a share that's slow to answer.
  const back = () => GET('/backups').then(setData).catch(e => setErr(e.message));
  useEffect(() => { back(); }, []);
  if (!data) return <Card title="Backups">{err ? <div className="form-error" role="alert">{err}</div> : <p><Spinner /> Loading…</p>}</Card>;
  const { backups, dir, auto, copy: c, copy_error: copyError, problems } = data;
  const run = async (what: string, path: string, say: (r: Row) => [string, string?]) => {
    setBusy(what);
    try { toast(...say(await api('POST', path, {}))); } catch (e) { toast((e as Error).message, 'bad'); }
    setBusy('');
    back();
  };
  const daily = backups.find((b: Row) => b.kind === 'daily');
  const failed = problems.find((p: Row) => p.key === 'daily');
  return <>
    <Card title="Backups"><div>
      <p>HaRM saves a copy of everything once a day. Saved logins stay encrypted inside.</p>
      {failed ? <p className="bad-text" role="alert">{`✗ ${failed.text}`}</p>
        : daily ? <p className="ok-text">{`✓ Newest backup: ${timeAgo(daily.at)}`}</p>
          : <p className="muted">{auto ? 'The first one is made within an hour after HaRM is set up.' : 'The daily backup is turned off on this server.'}</p>}
      <div className="inline"><Btn label={busy === 'now' ? <><Spinner /> Backing up…</> : 'Back up now'} cls="primary" disabled={!!busy} onClick={() => run('now', '/backups', r => [`Saved ${r.file}`])} />
        <BackupFile label="Restore from a file…" onPick={restoreDialog} /></div>
      {backups.length ? <ul className="plain-list backup-list">{(all ? backups : backups.slice(0, 5)).map((b: Row) => <li key={b.id}>
        <span><b>{fmtWhen(b.at)}</b>{backupName(b) ? ` · ${backupName(b)}` : ''}<span className="muted small">{` · ${size(b.size)}${b.place === 'copy' ? ' · on the second place only' : b.copied ? ' · also on the second place' : ''}`}</span></span>
        <Small label="Restore…" title={b.name} onClick={() => restoreDialog(b)} /></li>)}</ul> : null}
      {backups.length > 5 ? <button type="button" className="link-btn" onClick={() => setAll(a => !a)}>{all ? 'Show fewer' : `Show all ${backups.length}`}</button> : null}
      <label className="disc-field"><span>Keep the daily ones for</span>
        <select aria-label="Backups to keep" value={app.backup_keep} onChange={e => save({ backup_keep: +e.target.value })}>
          {[7, 14, 30, 90].map(n => <option key={n} value={n}>{`The last ${n} days`}</option>)}</select></label>
      <p className="muted small">{'Kept on the HaRM computer in '}<span className="mono">{dir}</span>.</p>
    </div></Card>
    <Card title="Copy to a second place"><div>
      <p>Each day’s backup is also copied to another disk, so one dead drive can’t take everything with it.</p>
      {c.dir ? <p><span className="badge ok">On</span> To <span className="mono">{c.dir}</span>{`, keeping the last ${c.keep}.`}</p> : <p><span className="badge muted">Off</span></p>}
      {c.dir && c.last ? <p className="small">{c.last.ok ? <span className="ok-text">{`✓ Copied ${timeAgo(c.last.at)}${c.last.copies ? ` · ${plural(c.last.copies, 'copy', 'copies')} there` : ''}`}</span>
        : <span className="bad-text">{`✗ ${timeAgo(c.last.at)}: ${c.last.error}`}</span>}</p> : null}
      {c.dir && copyError && c.last?.ok ? <p className="small warn-text">{`⚠ The second place ${copyError} right now.`}</p> : null}
      {c.dir && c.same_disk ? <p className="small warn-text">⚠ This folder is on the same disk as HaRM, so the copies go with it if that disk dies. Pick another disk if you can.</p> : null}
      <div className="inline"><Btn label="Choose a folder…" cls={c.dir ? '' : 'primary'} onClick={() => chooseSecondPlace(c, back)} />
        {c.dir ? <Btn label={busy === 'copy' ? <><Spinner /> Copying…</> : 'Copy now'} disabled={!!busy} onClick={() => run('copy', '/backup-copy/run', r => r.ok ? [`Copied ${r.file}`] : [r.error, 'bad'])} /> : null}</div>
      <p className="muted small">Logins stay encrypted in the copies, like in every backup. HaRM tells you on Home when copies stop arriving, and by your alerts if they’re on.</p>
    </div></Card>
  </>;
}
