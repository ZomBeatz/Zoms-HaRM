import { describe, expect, it } from 'vitest';
import { isNewer, parseNotes } from './update';

describe('updates', () => {
  it('compares versions like the server does', () => {
    expect(isNewer('0.3.10', '0.3.9')).toBe(true);
    expect(isNewer('0.4.0', '0.4.0-beta.1')).toBe(true);
    expect(isNewer('0.4.0-beta.1', '0.4.0')).toBe(false);
    expect(isNewer('0.3.6', '0.3.6')).toBe(false);
    expect(isNewer('0.3.5', '0.3.6')).toBe(false);
  });
  it('reads a changelog section: the headline, then the changes', () => {
    const n = parseNotes('**Short and sweet.**\n\n- **One:** first\n  and more of it\n- Fixed: `two`\n\nA note at the end.\n');
    expect(n.head).toBe('**Short and sweet.**');
    expect(n.items).toEqual(['**One:** first and more of it', 'Fixed: `two`', 'A note at the end.']);
  });
});
