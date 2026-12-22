/* Updates inside HaRM:
   - Update now: on Windows, the AppImage, and a .deb or .rpm on a desktop HaRM replaces itself (harm/updater.py);
     elsewhere it shows the one command to run, or for a copy run from its source, points to the control panel's button.
   - What's new: a release's notes (its CHANGELOG.md section) before updating, and the versions since the last
     one this browser saw, once, after updating.
   - Home asks once whether to check for new versions at all (it's off until someone says yes). */
import { useEffect, useState, type ReactNode } from 'react';
import { api, GET } from '../api/client';
import { S } from '../lib/state';
import { prefGet, prefSet, type Row } from '../lib/util';
import { choose, copy, modal, toast } from '../ui/overlay';
import { Btn, Spinner } from '../ui/bits';

const WAIT = 4 * 60_000;  // how long a restart may take before saying something's wrong
const SEEN = 'harm-seen-version';  // the newest version this browser has shown, for "HaRM was updated"
const CHANGELOG = 'https://github.com/ZomBeatz/Zoms-HaRM/blob/main/CHANGELOG.md';

/* ---------- versions: 0.4.0 is newer than 0.3.9, and than its own betas (0.4.0-beta.1) */
const nums = (v: string) => (v.match(/\d+/g) || []).slice(0, 3).map(Number);
function cmp(a: string, b: string) {
  const x = nums(a), y = nums(b);
  for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) - (y[i] || 0);
  return 0;
}
export const isNewer = (a: string, b: string) => cmp(a, b) > 0 || (cmp(a, b) === 0 && b.includes('-') && !a.includes('-'));

/* ---------- release notes: the CHANGELOG's few kinds of markdown, as plain React (never as HTML) */
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let at = 0;
  for (const m of text.matchAll(/\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https:\/\/[^)\s]+)\)/g)) {
    const i = m.index ?? 0;
    if (i > at) out.push(text.slice(at, i));
    if (m[1] != null) out.push(<b key={i}>{inline(m[1])}</b>);
    else if (m[2] != null) out.push(<code key={i}>{m[2]}</code>);
    else out.push(<a key={i} href={m[4]} target="_blank" rel="noopener">{m[3]}</a>);
    at = i + m[0].length;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

export function parseNotes(md: string): { head: string; items: string[] } {
  const head: string[] = [], items: string[] = [];
  for (const raw of md.split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    if (/^[-*] /.test(line)) items.push(line.slice(2));
    else if (items.length && /^\s/.test(raw)) items[items.length - 1] += ' ' + line;  // a bullet that wraps
    else if (items.length) items.push(line);
    else head.push(line);
  }
  return { head: head.join(' '), items };
}

/* The headline and the 4 main changes (the CHANGELOG puts them first), with the rest behind Show all. */
export function Notes({ md, first = 4 }: { md: string; first?: number }) {
  const { head, items } = parseNotes(md);
  const [all, setAll] = useState(false);
  return <div className="whats-new">
    {head ? <p>{inline(head)}</p> : null}
    {items.length ? <ul>{(all ? items : items.slice(0, first)).map((t, i) => <li key={i}>{inline(t)}</li>)}</ul> : null}
    {items.length > first ? <button type="button" className="link-btn" onClick={() => setAll(a => !a)}>
      {all ? 'Show fewer' : `Show all ${items.length} changes`}</button> : null}
  </div>;
}

/* Some versions' notes, from the CHANGELOG shipped with this HaRM. One version is named in the title. */
async function showChanges(title: string, pick: (v: string) => boolean) {
  let list: Row[] = [];
  try { list = ((await GET('/whats-new')).versions || []).filter((s: Row) => pick(s.version)); } catch { /* shown below */ }
  modal(list.length === 1 ? `What’s new in ${list[0].version}` : title, <div>
    {list.length ? list.map(s => <section key={s.version}>{list.length > 1 ? <h3>{s.version}</h3> : null}<Notes md={s.notes} /></section>)
      : <p>{'The list of changes is on GitHub.'}</p>}
    <div className="actions"><a className="button" href={CHANGELOG} target="_blank" rel="noopener">All changes ↗</a></div>
  </div>);
}
export const showThisVersion = () => {
  const cur = S.auth?.release || '';
  return showChanges(`What’s new in ${cur}`, v => cmp(v, cur) === 0);
};

/* ---------- Update now */

/* Follows the update without the usual session handling: HaRM goes away for a moment and comes back locked. */
async function ask(path: string): Promise<Row | null> {
  try {
    const r = await fetch('/api' + path, { credentials: 'same-origin', headers: { 'X-HaRM': '1' }, cache: 'no-store' });
    return r.ok ? await r.json() : null;
  } catch { return null; }
}

export const stepText = (s: Row) => s.step === 'downloading' ? `Downloading${s.pct != null ? ` ${s.pct}%` : '…'}`
  : s.step === 'checking' ? 'Checking the download…'
    : s.step === 'asking' ? 'The computer HaRM runs on is asking for its password. Type it there, and HaRM installs the update…'
      : 'Installing. HaRM closes for a moment and comes back by itself…';

const Command = ({ command }: { command: string }) => <>
  <p><code className="run-cmd">{command}</code></p>
  <div className="actions"><Btn label="⎘ Copy" cls="primary" onClick={() => copy(command, 'Copied the command')} /></div>
</>;

function Progress({ version, url, command }: { version: string; url: string; command?: string }) {
  const [s, setS] = useState<Row>({ step: 'downloading' });
  useEffect(() => {
    let stop = false, timer = 0, seen = Date.now();
    const tick = async () => {
      const auth = await ask('/auth/status');
      if (stop) return;
      if (auth?.release === version) { location.reload(); return; }
      const now = auth ? await ask('/update') : null;
      if (stop) return;
      if (['downloading', 'checking', 'asking'].includes(now?.step)) seen = Date.now();
      if (now && now.step !== 'idle') setS(now);
      if (now?.step === 'failed') return;
      if (Date.now() - seen > WAIT) { setS({ step: 'failed', error: 'HaRM hasn’t come back yet. Open the Zom’s HaRM app and press Start' }); return; }
      timer = window.setTimeout(tick, 1000);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [version]);
  if (s.step === 'failed') return <div role="alert"><p>{`${s.error}.`}</p>
    {command ? <><p>{'Or, in a terminal on the computer HaRM runs on, run:'}</p><Command command={command} /></> : null}
    <div className="actions"><a className="button" href={url} target="_blank" rel="noopener">Open the release page ↗</a></div></div>;
  return <div><p role="status"><Spinner /> {stepText(s)}</p>
    {s.step === 'downloading' && s.pct != null ? <progress className="update-progress" max={100} value={s.pct} aria-label="Download" /> : null}
    <p className="muted small">This page reloads when it’s done. Unlock HaRM again with your master password.</p></div>;
}

export async function updateNow(u: Row) {
  const h = u.how || {};
  if (!h.can && h.command) {
    modal(`Update to ${u.latest}`, <div>
      {h.in_panel ? <p>{'On the computer HaRM runs on, open the '}<b>Zom’s HaRM</b>{' app (its control panel) and press '}<b>Update now</b>{' there. It installs the new version and restarts HaRM.'}</p> : null}
      <p>{h.in_panel ? 'Or, in a terminal on that computer, run:' : h.kind === 'docker' ? 'On the server, in the folder with docker-compose.yml, run:' : 'In a terminal on the computer HaRM runs on, run:'}</p>
      <Command command={h.command} />
      <p className="muted small">{`Your data is kept.${h.restart === 'panel' ? ' Then press Restart in the Zom’s HaRM app.' : ''}`}</p>
    </div>);
    return;
  }
  const password = h.asks_password ? ' The computer HaRM runs on asks for its own password (the one you sign in to it with) to install it.' : '';
  if (await choose(`Update to ${u.latest}?`, `HaRM downloads the new version, checks it, installs it and starts again.${password} It’s away for about a minute, for phones and other tabs too, and terminals and file copies that are open stop. Your data is kept.`,
    [['no', 'Not now'], ['yes', 'Update now', 'primary']]) !== 'yes') return;
  try { await api('POST', '/update'); } catch (e) { toast((e as Error).message, 'bad'); return; }
  modal(`Updating to ${u.latest}`, <Progress version={u.latest} url={u.url} command={h.command || undefined} />);
}

export function UpdateButton({ u }: { u: Row }) {
  return u.how?.can || u.how?.command ? <Btn label="Update now" cls="sm primary" onClick={() => updateNow(u)} /> : null;
}

/* A newer release's notes, with Update now. */
export function showRelease(u: Row) {
  const m = modal(`What’s new in ${u.latest}`, <div>
    {u.notes ? <Notes md={u.notes} /> : <p>{'The release page lists what changed.'}</p>}
    <div className="actions">
      {u.how?.can || u.how?.command ? <Btn label="Update now" cls="primary" onClick={() => { m.close(true); updateNow(u); }} /> : null}
      <a className="button" href={u.url} target="_blank" rel="noopener">Release page ↗</a>
    </div>
  </div>);
}

/* ---------- on Home */

/* "Zom's HaRM 0.3.7 is out", until it's installed or hidden. */
export function UpdateBanner({ u }: { u: Row }) {
  const [hidden, setHidden] = useState(() => prefGet('harm-update-hidden') === u.latest);
  if (!u.newer || hidden) return null;
  return <div className="banner"><span>{`Zom’s HaRM ${u.latest} is out.`}</span><UpdateButton u={u} />
    <Btn label="What’s new" cls="sm" onClick={() => showRelease(u)} />
    <button type="button" className="icon-btn banner-x" aria-label="Hide" onClick={() => { prefSet('harm-update-hidden', u.latest); setHidden(true); }}>✕</button></div>;
}

/* "HaRM was updated to 0.3.7", once on each browser, with what changed since the version it saw before. */
export function UpdatedBanner() {
  const cur = S.auth?.release || '';
  const [seen, setSeen] = useState(() => prefGet(SEEN));
  useEffect(() => {
    // The first visit, or an older version again: remember this one and say nothing.
    if (cur && (!seen || (seen !== cur && !isNewer(cur, seen)))) { prefSet(SEEN, cur); setSeen(cur); }
  }, [cur, seen]);
  if (!cur || !seen || seen === cur || !isNewer(cur, seen)) return null;
  const done = () => { prefSet(SEEN, cur); setSeen(cur); };
  const from = seen;
  return <div className="banner"><span>{`Zom’s HaRM was updated to ${cur}.`}</span>
    <Btn label="What’s new" cls="sm primary" onClick={() => { done(); showChanges(`What’s new since ${from}`, v => isNewer(v, from) && !isNewer(v, cur)); }} />
    <button type="button" className="icon-btn banner-x" aria-label="Hide" onClick={done}>✕</button></div>;
}

/* Asked once (by anyone signed in): checking for new versions is off until someone says yes. */
export function UpdateAsk({ u, then }: { u: Row; then: () => void }) {
  const [answered, setAnswered] = useState(false);
  if (answered || u.enabled !== false || u.asked !== false) return null;
  const answer = async (yes: boolean) => {
    try { await api('POST', '/settings/app', { update_check: yes, update_asked: true }); } catch (e) { toast((e as Error).message, 'bad'); return; }
    setAnswered(true);  // gone at once; asking GitHub can take a few seconds
    toast(yes ? 'HaRM tells you here when a new version is out' : 'Turn it on any time in Settings > About');
    then();
  };
  return <div className="banner"><span><b>{'Stay up to date? '}</b>{'HaRM can tell you when a new version is out and help you update. It asks GitHub about twice a day, and nothing about you or your gear is sent.'}</span>
    <Btn label="Tell me about new versions" cls="sm primary" onClick={() => answer(true)} />
    <Btn label="No thanks" cls="sm" onClick={() => answer(false)} /></div>;
}
