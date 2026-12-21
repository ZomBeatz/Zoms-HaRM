/* Features: whole areas of HaRM that Settings > Features (or the setup guide) can turn off for everyone using
 * this HaRM. Off hides them everywhere (the menu, Home, + New, search, the guide) and the server stops their
 * background work. Nothing is deleted: turning one back on brings everything back as it was. */
import { useState } from 'react';
import { api } from '../api/client';
import { S, useApp } from './state';
import { toast } from '../ui/overlay';

export type Feature = 'monitoring' | 'services' | 'admin' | 'virtual' | 'network' | 'places' | 'parts' | 'builder' | 'money';

export const FEATURES: { key: Feature; label: string; what: string; group: 'run' | 'keep' }[] = [
  { key: 'monitoring', group: 'run', label: 'Online checks', what: 'Status, the uptime report, and alerts when a device or service stops answering.' },
  { key: 'services', group: 'run', label: 'Services', what: 'Your web apps as cards with Open buttons, and favorites on Home.' },
  { key: 'admin', group: 'run', label: 'Admin over SSH', what: 'Maintenance (updates, drive health, backups), Docker, Actions, Run on machines, and a device’s terminal, files and screen.' },
  { key: 'virtual', group: 'run', label: 'Virtual machines', what: 'VMs, containers, clusters and Proxmox.' },
  { key: 'network', group: 'run', label: 'Networks and discovery', what: 'Subnets, VLANs and free addresses, Discover, and the watch for new devices on the network.' },
  { key: 'places', group: 'keep', label: 'Racks and places', what: 'Racks, shelves and bins, rooms and buildings, and the cables between devices.' },
  { key: 'parts', group: 'keep', label: 'Spare parts', what: 'Components: drives, memory and cards on the shelf, and which ones fit where.' },
  { key: 'builder', group: 'keep', label: 'PC builder', what: 'Plan PC builds from the parts library, with compatibility checks and a budget.' },
  { key: 'money', group: 'keep', label: 'Prices and warranty', what: 'What you paid, what it’s worth now, and warranty reminders.' },
];

/* One-click choices in Settings and the setup guide. */
export const PRESETS: { label: string; what: string; off: Feature[] }[] = [
  { label: 'Everything', what: 'Monitor, run and keep track of all your gear.', off: [] },
  { label: 'Monitoring and admin', what: 'Is it up, keep it updated, sign in to it. No spare parts, racks or PC builds.', off: ['places', 'parts', 'builder', 'money'] },
  { label: 'Inventory', what: 'What you own, where it is and what’s inside. No online checks or SSH.', off: ['monitoring', 'services', 'admin'] },
];

const offList = (): Feature[] => (S.caps?.features_off || []) as Feature[];
export const on = (f: Feature) => !offList().includes(f);

/* Which feature a page belongs to (pages not listed are always there). */
const PAGE_FEATURE: Record<string, Feature> = {
  status: 'monitoring', uptime: 'monitoring', services: 'services',
  maintenance: 'admin', actions: 'admin', run: 'admin', terminal: 'admin', files: 'admin', vnc: 'admin',
  virtual: 'virtual', clusters: 'virtual', networks: 'network', discover: 'network',
  racks: 'places', locations: 'places', connections: 'places',
  components: 'parts', 'scan-part': 'parts', builds: 'builder', library: 'builder',
};
export const pageFeature = (page: string): Feature | undefined => PAGE_FEATURE[page];
/* "#/racks/3?x=1" or "racks" → whether that page is turned on. */
export const pageOn = (link: string) => {
  const f = PAGE_FEATURE[String(link).replace(/^#?\/?/, '').split(/[/?]/)[0]];
  return !f || on(f);
};
export const featureLabel = (f: Feature) => FEATURES.find(x => x.key === f)?.label || f;

/* Fields of the add and edit forms that belong to a feature. */
const FIELD_FEATURE: Record<string, Feature> = {
  purchase_date: 'money', purchase_price: 'money', msrp: 'money', market_value: 'money', value_checked: 'money',
  vendor: 'money', warranty_until: 'money',
};
export const fieldOn = (k: string) => { const f = FIELD_FEATURE[k]; return !f || on(f); };

export async function saveFeatures(off: Feature[]) {
  try {
    const r = await api('POST', '/settings/app', { features_off: off });
    S.caps = { ...S.caps, features_off: r.features_off };
    useApp.setState(s => ({ tick: s.tick + 1, lkTick: s.lkTick + 1 }));  // the page and the menu
    return true;
  } catch (e) { toast((e as Error).message, 'bad'); return false; }
}

/* The switches, with the one-click choices above them. Used in Settings and the setup guide. */
export function FeaturePicker({ compact = false, onChange }: { compact?: boolean; onChange?: () => void }) {
  const [, redraw] = useState(0);
  const off = offList();
  const same = (a: Feature[], b: Feature[]) => a.length === b.length && a.every(x => b.includes(x));
  const set = async (next: Feature[]) => { if (await saveFeatures(next)) { redraw(n => n + 1); onChange?.(); } };
  const group = (g: 'run' | 'keep', title: string) => <fieldset className="feature-group">
    <legend>{title}</legend>
    {FEATURES.filter(f => f.group === g).map(f => <label key={f.key} className="check feature-pick">
      <input type="checkbox" checked={!off.includes(f.key)}
        onChange={e => set(e.target.checked ? off.filter(x => x !== f.key) : [...off, f.key])} />
      <span><b>{f.label}</b>{compact ? null : <span className="muted small">{f.what}</span>}</span>
    </label>)}
  </fieldset>;
  return <div className="feature-picker">
    <div className="feature-presets" role="group" aria-label="Quick choices">{PRESETS.map(p => (
      <button key={p.label} type="button" className={'feature-preset' + (same(off, p.off) ? ' active' : '')} aria-pressed={same(off, p.off)} onClick={() => set(p.off)}>
        <b>{p.label}</b><span>{p.what}</span>
      </button>))}</div>
    <div className="feature-groups">
      {group('run', 'Run your gear')}
      {group('keep', 'Keep track of your gear')}
    </div>
  </div>;
}

/* What a page shows when its feature is off. */
export function FeatureOff({ f }: { f: Feature }) {
  const [busy, setBusy] = useState(false);
  return <div className="card onboarding feature-off">
    <h3>{`${featureLabel(f)} is turned off`}</h3>
    <p>{`${FEATURES.find(x => x.key === f)?.what || ''} It was turned off in Settings > Features. Nothing was deleted: turn it back on to see everything again.`}</p>
    <p><button type="button" className="primary" disabled={busy} onClick={async () => { setBusy(true); await saveFeatures(offList().filter(x => x !== f)); setBusy(false); }}>
      {`Turn ${featureLabel(f).toLowerCase()} on`}</button>{' '}<a className="button" href="#/settings?s=features">Settings</a></p>
  </div>;
}
