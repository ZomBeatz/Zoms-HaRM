/* The demo's welcome: a guided tour of the main pages, or exploring on your own with a “What to try”
 * list on Home that ticks itself off. Only in the demo (the online one, or scripts/demo.py). */
import { useEffect, useState } from 'react';
import { create } from 'zustand';
import { GET } from '../api/client';
import { S } from '../lib/state';
import { prefGet, prefSet, type Row } from '../lib/util';
import { modal } from '../ui/overlay';
import { Card } from '../ui/bits';

export const isDemo = () => !!(S.auth?.demo || window.harmDemo);
const START = 'harm-demo-start';  // set once the welcome has been answered
const TRIED = 'harm-demo-tried';
const HIDE_LIST = 'harm-demo-list-hidden';
const quiet = () => /[?&]shot=/.test(location.search);  // the guide's screenshots

/* The demo's ids, looked up once: the tour and the list link to real pages. */
interface Ids { pve1: number; docker: number; rack: number; lan: number; build: number; term: string }
let ids: Promise<Ids> | null = null;
function demoIds(): Promise<Ids> {
  ids ??= Promise.all([GET('/devices'), GET('/racks'), GET('/networks'), GET('/builds').catch(() => []), GET('/run/targets?files=1').catch(() => [])])
    .then(([d, r, n, b, t]: Row[][]) => {
      const by = (list: Row[], name: string) => list.find(x => x.name === name)?.id ?? list[0]?.id ?? 0;
      const pve1 = by(d, 'pve1');
      const x = t.find(y => y.device_id === pve1) || t[0];
      const term = x ? new URLSearchParams({ d: String(x.device_id), h: x.host, p: String(x.port || 22), c: String(x.credential_id), u: x.username }).toString() : '';
      if (t.length) prefSet('harm-run-pick', JSON.stringify(t.filter(y => !y.windows).map(y => y.device_id)));
      return { pve1, docker: by(d, 'docker'), rack: by(r, 'Main rack'), lan: by(n, 'Home LAN'), build: b[0]?.id ?? 0, term };
    })
    .catch(e => { ids = null; throw e; });  // asked again next time
  return ids;
}

// ---------------------------------------------------------------- the guided tour

interface Step { title: string; text: string; hash: (i: Ids) => string; spot?: string }
const STEPS: Step[] = [
  { title: 'Home', hash: () => '#/dashboard', spot: '.attention',
    text: 'What needs you right now: a machine that dropped off, a failing drive, a certificate running out, updates waiting. Your open tasks are next to it.' },
  { title: 'A rack', hash: i => `#/racks/${i.rack}`,
    text: 'Racks from the front and the back. Click a device to open it, or an empty U to put one there. Shelves, bins and totes work the same way.' },
  { title: 'A device', hash: i => `#/devices/${i.pve1}`, spot: '.page-actions',
    text: 'Everything about one machine: where it is, its addresses, one-tap logins, notes and tasks. 🔌 Connect opens its terminal, its files or its screen.' },
  { title: 'Drives and parts', hash: i => `#/devices/${i.pve1}?tab=hardware`,
    text: 'Drive bays you fill by tapping, RAID math, memory and cards. Bay 3 shows its failing drive in red, and the parts list says what failed.' },
  { title: 'A terminal in HaRM', hash: i => i.term ? `#/terminal?${i.term}` : '#/run',
    text: 'Signed in with the saved login, right in the page. In the demo the machines are pretend: try qm list, df -h or cat /etc/hosts, then type help.' },
  { title: 'Files on a machine', hash: i => i.term ? `#/files?${i.term.replace(/&u=[^&]*/, '')}` : '#/run',
    text: 'Browse, upload, download and edit. Tick a few to zip them or copy them to another machine, or ≠ to compare a file across machines.' },
  { title: 'Run on many machines', hash: () => '#/run?cmd=uptime%0Adf%20-h%20%2F',
    text: 'One command on every machine you tick, each with its own saved login, and every answer side by side. Press Run to try it.' },
  { title: 'Status', hash: () => '#/status',
    text: 'Which devices and services answer, room by room, with a day of history. Alex’s desktop went offline, pve2 dropped off for a while overnight, and Pi-hole stopped 20 minutes ago.' },
  { title: 'Docker containers', hash: i => `#/devices/${i.docker}?tab=containers`,
    text: 'Containers on a machine, and which have newer images. Update, restart, stop or read the logs in one click: try Update on nextcloud.' },
  { title: 'Networks and IPs', hash: i => `#/networks/${i.lan}`,
    text: 'Every address on a network: who uses what, conflicts, and the next free addresses. VLANs, DHCP ranges and cables are here too.' },
  { title: 'Spare parts', hash: () => '#/components',
    text: 'Drives, memory, cards and cables, and where each one is: a bin, a tote or inside a machine. Sort by interface or size to find one that fits.' },
  { title: 'Logins', hash: () => '#/vault',
    text: 'Passwords and 2FA codes, encrypted with your master password. Open goes straight to the iDRAC or web page and copies the password.' },
  { title: 'Your turn', hash: () => '#/dashboard', spot: '.demo-try',
    text: 'That’s the tour. The What to try list on Home has more, and ticks itself off as you go. Nothing you change here leaves this demo.' },
];

const useTour = create<{ step: number | null }>(() => ({ step: null }));
export const startTour = () => { prefSet(START, 'tour'); useTour.setState({ step: 0 }); };
const endTour = () => useTour.setState({ step: null });

function TourPanel({ step }: { step: number }) {
  const s = STEPS[step];
  const last = step === STEPS.length - 1;
  useEffect(() => {
    let gone = false;
    demoIds().then(i => {
      if (gone) return;
      const h = s.hash(i);
      if (location.hash !== h) location.hash = h;
      if (!s.spot) return;
      // Point at the part the step talks about, once the page has drawn it.
      let n = 0;
      const look = () => {
        const el = document.querySelector<HTMLElement>(`#view ${s.spot}`);
        if (el) { el.classList.add('tour-spot'); el.scrollIntoView({ block: 'center', behavior: 'smooth' }); } else if (n++ < 30 && !gone) setTimeout(look, 150);
      };
      look();
    }).catch(() => { /* the step's text still shows; the page stays where it is */ });
    return () => { gone = true; document.querySelectorAll('.tour-spot').forEach(e => e.classList.remove('tour-spot')); };
  }, [step, s]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('.modal')) endTour(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);
  return <section className="tour" role="dialog" aria-label="Guided tour" aria-live="polite">
    <div className="tour-head"><span className="muted small">{`Tour · ${step + 1} of ${STEPS.length}`}</span>
      <button type="button" className="icon-btn" aria-label="End the tour" onClick={endTour}>✕</button></div>
    <h3>{s.title}</h3>
    <p>{s.text}</p>
    <div className="tour-bar" aria-hidden="true"><span className={`tour-fill tour-fill-${Math.round(((step + 1) / STEPS.length) * 20) * 5}`} /></div>
    <div className="tour-buttons">
      {step ? <button type="button" className="button" onClick={() => useTour.setState({ step: step - 1 })}>← Back</button> : <span />}
      {last ? <button type="button" className="button primary" onClick={endTour}>Explore on my own</button>
        : <button type="button" className="button primary" onClick={() => useTour.setState({ step: step + 1 })}>Next →</button>}
    </div>
  </section>;
}

// ---------------------------------------------------------------- the welcome

function welcome() {
  const m = modal('Welcome to the Zom’s HaRM demo', ctl => <div className="demo-welcome">
    <p>A made-up home lab to try everything on: racks, servers, spare parts, networks and logins, and pretend machines to open a terminal or files on. Nothing you do leaves this demo.</p>
    <div className="demo-choices">
      <button type="button" className="demo-choice primary" onClick={() => { ctl.close(true); startTour(); }}>
        <span className="demo-choice-ico" aria-hidden="true">🧭</span><b>Show me around</b><span className="muted small">A guided tour of 13 pages, about 3 minutes. Leave it any time.</span></button>
      <button type="button" className="demo-choice" onClick={() => { prefSet(START, 'explore'); ctl.close(true); }}>
        <span className="demo-choice-ico" aria-hidden="true">🗺</span><b>Let me explore</b><span className="muted small">Look around on your own, with a list of things to try on Home.</span></button>
    </div>
  </div>, { cls: 'demo-welcome-modal' });
  m.onClose = () => { if (!prefGet(START)) prefSet(START, 'explore'); };
}

// ---------------------------------------------------------------- what to try (on Home)

/* Each item ticks when the visitor does it: `did` matches a request HaRM makes (typing in a terminal,
   saving a file, pressing Run…), `seen` a page opened outside the tour. The tour itself ticks nothing. */
interface Try { key: string; label: string; href: (i: Ids) => string; seen?: RegExp; did?: (p: string, b: Row) => boolean }
const TRY: Try[] = [
  { key: 'rack', label: 'Open a rack and click a device in it', href: i => `#/racks/${i.rack}` },  // see fromRack below
  { key: 'terminal', label: 'Open a terminal on pve1 and type help', href: i => i.term ? `#/terminal?${i.term}` : '#/run', did: p => /^\/terminal\/[^/]+\/input$/.test(p) },
  { key: 'files', label: 'Edit a file in Files and save it', href: i => i.term ? `#/files?${i.term.replace(/&u=[^&]*/, '')}` : '#/run', did: (p, b) => /^\/files\/[^/]+\/do$/.test(p) && b?.op === 'write' },
  { key: 'run', label: 'Run one command on six machines', href: () => '#/run?cmd=uptime', did: p => /^\/devices\/\d+\/run$/.test(p) },
  { key: 'docker', label: 'Update a Docker container', href: i => `#/devices/${i.docker}?tab=containers`, did: (p, b) => /\/docker\/op$/.test(p) && b?.op === 'update' },
  { key: 'status', label: 'See what’s offline on Status', href: () => '#/status', seen: /^#\/status/ },
  { key: 'ip', label: 'Find a free IP address', href: i => `#/networks/${i.lan}`, seen: /^#\/networks\/\d/ },
  { key: 'spares', label: 'Find a spare drive that fits pve1', href: () => '#/components', seen: /^#\/components/ },
  { key: 'build', label: 'Check a PC build for problems', href: i => i.build ? `#/builds/${i.build}` : '#/builds', seen: /^#\/builds\/\d/ },
  { key: 'vault', label: 'Open a login and its 2FA code', href: () => '#/vault', did: p => /^\/credentials\/\d+\/reveal$/.test(p) },
  { key: 'search', label: 'Search for “R730” in the box at the top', href: () => '#/search?q=R730', seen: /^#\/search\?q=./ },
  { key: 'lock', label: 'Lock HaRM, then unlock it (demo-password)', href: () => '#/dashboard' },  // demoUnlocked
];
const tried = (): string[] => { try { return JSON.parse(prefGet(TRIED) || '[]'); } catch { return []; } };
function markTried(key: string) { const t = tried(); if (!t.includes(key)) prefSet(TRIED, JSON.stringify([...t, key])); }

export function WhatToTry() {
  const [i, setI] = useState<Ids | null>(null);
  const [hidden, setHidden] = useState(() => prefGet(HIDE_LIST) === '1');
  useEffect(() => { if (isDemo()) demoIds().then(setI).catch(() => {}); }, []);
  if (!isDemo() || hidden || quiet()) return null;
  const done = tried();
  return <Card title={`What to try · ${done.filter(k => TRY.some(t => t.key === k)).length} of ${TRY.length}`} cls="demo-try"
    actions={<>
      <button type="button" className="button sm primary" onClick={startTour}>🧭 Guided tour</button>
      <button type="button" className="icon-btn" aria-label="Hide this list" onClick={() => { prefSet(HIDE_LIST, '1'); setHidden(true); }}>✕</button></>}>
    <ul className="plain demo-try-list">{TRY.map(t => <li key={t.key} className={done.includes(t.key) ? 'done' : ''}>
      <span className="demo-tick" aria-hidden="true">{done.includes(t.key) ? '✓' : '○'}</span>
      {i ? <a href={t.href(i)}>{t.label}</a> : <span>{t.label}</span>}
      {done.includes(t.key) ? <span className="sr-only"> (done)</span> : null}</li>)}</ul>
  </Card>;
}

// ---------------------------------------------------------------- mounted once, in the shell

export function DemoGuide() {
  const step = useTour(s => s.step);
  useEffect(() => {
    if (!isDemo()) return;
    (window as unknown as { harmTour?: () => void }).harmTour = startTour;
    if (quiet()) return;  // the guide's screenshots start the tour themselves
    // A link to one page (“Try it in the demo” in the guide) opens that page; Home offers the tour later.
    if (!prefGet(START)) {
      if (/^#?\/?(dashboard)?$/.test(location.hash)) setTimeout(welcome, 400); else prefSet(START, 'link');
    }
    const touring = () => useTour.getState().step != null;
    const on = (e?: HashChangeEvent) => {
      if (touring()) return;
      for (const t of TRY) if (t.seen?.test(location.hash)) markTried(t.key);
      // A device opened from a rack (clicked in it, not through the tour).
      if (e && /#\/racks\/\d/.test(e.oldURL) && /^#\/devices\/\d/.test(location.hash)) markTried('rack');
    };
    const did = (e: Event) => {
      const { path, body } = (e as CustomEvent).detail;
      for (const t of TRY) if (t.did?.(path, body || {})) markTried(t.key);
    };
    on();
    window.addEventListener('hashchange', on);
    window.addEventListener('harm-api', did);
    return () => { window.removeEventListener('hashchange', on); window.removeEventListener('harm-api', did); };
  }, []);
  return step == null ? null : <TourPanel step={step} />;
}

/* After unlocking in the demo: one more thing tried. */
export const demoUnlocked = () => { if (isDemo()) markTried('lock'); };
