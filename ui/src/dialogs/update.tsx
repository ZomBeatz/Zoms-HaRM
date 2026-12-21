/* Update now: on Windows and the AppImage HaRM replaces itself (harm/updater.py); elsewhere this shows
   the one command to run. */
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { Row } from '../lib/util';
import { choose, copy, modal, toast } from '../ui/overlay';
import { Btn, Spinner } from '../ui/bits';

const WAIT = 4 * 60_000;  // how long a restart may take before saying something's wrong

/* Follows the update without the usual session handling: HaRM goes away for a moment and comes back locked. */
async function ask(path: string): Promise<Row | null> {
  try {
    const r = await fetch('/api' + path, { credentials: 'same-origin', headers: { 'X-HaRM': '1' }, cache: 'no-store' });
    return r.ok ? await r.json() : null;
  } catch { return null; }
}

export const stepText = (s: Row) => s.step === 'downloading' ? `Downloading${s.pct != null ? ` ${s.pct}%` : '…'}`
  : s.step === 'checking' ? 'Checking the download…' : 'Installing. HaRM closes for a moment and comes back by itself…';

function Progress({ version, url }: { version: string; url: string }) {
  const [s, setS] = useState<Row>({ step: 'downloading' });
  useEffect(() => {
    let stop = false, timer = 0, seen = Date.now();
    const tick = async () => {
      const auth = await ask('/auth/status');
      if (stop) return;
      if (auth?.release === version) { location.reload(); return; }
      const now = auth ? await ask('/update') : null;
      if (stop) return;
      if (now?.step === 'downloading' || now?.step === 'checking') seen = Date.now();
      if (now && now.step !== 'idle') setS(now);
      if (now?.step === 'failed') return;
      if (Date.now() - seen > WAIT) { setS({ step: 'failed', error: 'HaRM hasn’t come back yet. Open the Zom’s HaRM app and press Start' }); return; }
      timer = window.setTimeout(tick, 1000);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [version]);
  if (s.step === 'failed') return <div role="alert"><p>{`${s.error}.`}</p>
    <div className="actions"><a className="button" href={url} target="_blank" rel="noopener">Open the release page ↗</a></div></div>;
  return <div><p role="status"><Spinner /> {stepText(s)}</p>
    {s.step === 'downloading' && s.pct != null ? <progress className="update-progress" max={100} value={s.pct} aria-label="Download" /> : null}
    <p className="muted small">This page reloads when it’s done. Unlock HaRM again with your master password.</p></div>;
}

async function updateNow(u: Row) {
  if (u.how?.command) {
    modal(`Update to ${u.latest}`, <div>
      <p>{u.how.kind === 'docker' ? 'On the server, in the folder with docker-compose.yml, run:' : 'In a terminal on the computer HaRM runs on, run:'}</p>
      <p><code className="run-cmd">{u.how.command}</code></p>
      <div className="actions"><Btn label="⎘ Copy" cls="primary" onClick={() => copy(u.how.command, 'Copied the command')} /></div>
      <p className="muted small">Your data is kept.{u.how.kind === 'docker' ? '' : ' Then press Restart in the Zom’s HaRM app.'}</p>
    </div>);
    return;
  }
  if (await choose(`Update to ${u.latest}?`, `HaRM downloads the new version, checks it, installs it and starts again. It’s away for about a minute, for phones and other tabs too, and terminals and file copies that are open stop. Your data is kept.`,
    [['no', 'Not now'], ['yes', 'Update now', 'primary']]) !== 'yes') return;
  try { await api('POST', '/update'); } catch (e) { toast((e as Error).message, 'bad'); return; }
  modal(`Updating to ${u.latest}`, <Progress version={u.latest} url={u.url} />);
}

export function UpdateButton({ u }: { u: Row }) {
  return u.how?.can || u.how?.command ? <Btn label="Update now" cls="sm primary" onClick={() => updateNow(u)} /> : null;
}
