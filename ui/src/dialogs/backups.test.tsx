import { describe, expect, it } from 'vitest';
import { backupName, compareRows } from './backups';

describe('backups', () => {
  it('compares a backup with now, leaving out what neither has', () => {
    expect(compareRows({ devices: 7, credentials: 0, racks: 0 }, { devices: 3, credentials: 2, racks: 0 })
      .map(r => [r.label, r.then, r.now])).toEqual([['Devices', 7, 3], ['Logins', 0, 2]]);
    expect(compareRows({ devices: 1 }).map(r => r.label)).toEqual(['Devices']);
  });
  it('names the backups HaRM makes besides the daily ones, and shows a file of your own by its name', () => {
    expect([{ kind: 'daily', name: 'harm-20261222.db' }, { kind: 'undo' }, { kind: 'update' }, { kind: 'other', name: 'mine.db' }].map(backupName))
      .toEqual(['', 'Before a restore', 'Before an update', 'mine.db']);
  });
});
