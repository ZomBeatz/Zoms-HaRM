/* The audit log in plain words: what happened, and to what. */
import { A } from '../ui/bits';
import type { Row } from './util';
import { pageOn } from './features';

/* "terminal-open" → "Terminal open", "totp_enabled" → "2FA enabled". */
export const auditWord = (a: string) => { const t = String(a || '').replace(/[-_]+/g, ' ').replace(/\btotp\b/gi, '2FA'); return t.charAt(0).toUpperCase() + t.slice(1); };
const AUDIT_THINGS: Record<string, [string, string?]> = {
  devices: ['Device', '#/devices/'], components: ['Part', '#/components?id='], credentials: ['Login'], networks: ['Network', '#/networks/'],
  racks: ['Holder', '#/racks/'], locations: ['Location', '#/locations/'], services: ['Service'], connections: ['Cable'], builds: ['Build', '#/builds/'],
  build_items: ['Build part'], notes: ['Note'], actions: ['Action'], catalog_parts: ['Library part'], clusters: ['Cluster', '#/clusters/'],
  interfaces: ['Address'], device_slots: ['Slot'], settings: ['Settings'],
};
export function AuditTarget({ r }: { r: Row }) {
  const [word, link] = AUDIT_THINGS[r.entity] || [auditWord(r.entity)];
  const text = `${word}${r.entity_id ? ' #' + r.entity_id : ''}`;
  return link && r.entity_id && r.action !== 'delete' && pageOn(link) ? <A href={link + r.entity_id}>{text}</A> : <>{text}</>;
}

