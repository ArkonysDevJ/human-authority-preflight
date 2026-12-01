// SPDX-License-Identifier: AGPL-3.0-or-later
// N1. read-run with a fake SQL client: no PostgreSQL, no files outside a temporary directory.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { test } from 'node:test';
import { ReadRunError, RequestNotFoundError, RoleRefusedError, assertRoles, readPassword, readRun, rolesFromEnv, writeRecord } from '../../src/read-run.js';
import type { ClientParams, QueryResult, SqlClient } from '../../src/read-run.js';

const RID = '3f2b8c1e-5a47-4d9e-9b6a-0c1d2e3f4a5b';
const COMMIT = '0123456789abcdef0123456789abcdef01234567';
const PASSWORD = 'S3cr3t-pw-xyz';
const SETTINGS = { host: 'hap-db', port: 5432, database: 'hap', secretDir: '/unused' } as const;
const ROLES = { agent: 'hap_agent', observer: 'hap_observer' } as const;

interface Log {
  users: string[];
  statements: { user: string; sql: string }[];
  ended: string[];
}

interface FakeOptions {
  noRequest?: boolean;
  connectError?: Error;
  history?: Record<string, unknown>[];
}

function fakeFactory(log: Log, opts: FakeOptions = {}): (p: ClientParams) => SqlClient {
  return (p) => {
    log.users.push(p.user);
    return {
      connect: async () => {
        if (opts.connectError !== undefined) throw opts.connectError;
      },
      query: async (sql: string): Promise<QueryResult> => {
        log.statements.push({ user: p.user, sql });
        if (sql.includes('hap.requests') && !opts.noRequest) {
          return {
            rows: [
              {
                request_id: RID,
                operation: 'increment',
                target: 'A',
                status: 'executed',
                created_at: '2026-11-30T10:00:00.000001Z',
                expires_at: '2026-11-30T10:01:30.000001Z',
                outcome: 'executed',
                params: { amount: 1 },
                result: null,
                updated_at: '2026-11-30T10:00:05.500000Z',
              },
            ],
          };
        }
        if (sql.includes('hap.requests')) return { rows: [] };
        if (sql.includes('hap.invocation_history')) return { rows: opts.history ?? [] };
        if (sql.includes('hap.resource')) {
          return {
            rows: [
              { counter_name: 'A', counter_value: '1', updated_at: '2026-11-30T10:00:05.5Z' },
              { counter_name: 'B', counter_value: '0', updated_at: '2026-11-30T09:00:00Z' },
            ],
          };
        }
        if (sql.includes('now()')) return { rows: [{ exported_at: '2026-11-30T10:05:00.123456Z' }] };
        return { rows: [] };
      },
      end: async () => {
        log.ended.push(p.user);
      },
    };
  };
}

const newLog = (): Log => ({ users: [], statements: [], ended: [] });
const okPassword = (): string => PASSWORD;

test('readRun: uses only hap_agent and hap_observer, and ends every client', async () => {
  const log = newLog();
  await readRun({ requestId: RID, hapCommit: COMMIT, settings: SETTINGS, roles: ROLES, factory: fakeFactory(log), readPassword: okPassword });
  assert.deepEqual([...new Set(log.users)].sort(), ['hap_agent', 'hap_observer']);
  assert.equal(log.ended.length, 2);
});

test('readRun: each role reads only its own tables', async () => {
  const log = newLog();
  await readRun({ requestId: RID, hapCommit: COMMIT, settings: SETTINGS, roles: ROLES, factory: fakeFactory(log), readPassword: okPassword });
  const by = (u: string): string[] => log.statements.filter((s) => s.user === u).map((s) => s.sql);
  assert.ok(by('hap_agent').some((s) => s.includes('hap.requests')));
  assert.ok(by('hap_agent').some((s) => s.includes('hap.invocation_history')));
  assert.ok(!by('hap_agent').some((s) => s.includes('hap.resource') || s.includes('hap.approvals')));
  assert.ok(by('hap_observer').some((s) => s.includes('hap.resource')));
  assert.ok(!by('hap_observer').some((s) => s.includes('hap.requests') || s.includes('hap.approvals')));
});

test('readRun: every transaction is read-only and repeatable read before any select', async () => {
  const log = newLog();
  await readRun({ requestId: RID, hapCommit: COMMIT, settings: SETTINGS, roles: ROLES, factory: fakeFactory(log), readPassword: okPassword });
  for (const user of ['hap_agent', 'hap_observer']) {
    const sqls = log.statements.filter((s) => s.user === user).map((s) => s.sql);
    const firstSelect = sqls.findIndex((s) => /^\s*select/i.test(s));
    assert.ok(firstSelect > 0);
    const before = sqls.slice(0, firstSelect).join(';').toUpperCase();
    assert.match(before, /REPEATABLE READ/);
    assert.match(before, /READ ONLY/);
    assert.ok(!sqls.some((s) => /\b(insert|update|delete|create|alter|drop|grant)\b/i.test(s)));
  }
});

test('readRun: the request id is a bound parameter, never concatenated', async () => {
  const log = newLog();
  await readRun({ requestId: RID, hapCommit: COMMIT, settings: SETTINGS, roles: ROLES, factory: fakeFactory(log), readPassword: okPassword });
  assert.ok(!log.statements.some((s) => s.sql.includes(RID)));
});

test('readRun: refuses any other role before reading a secret or connecting', async () => {
  for (const bad of [
    { agent: 'hap_executor', observer: 'hap_observer' },
    { agent: 'hap_decider', observer: 'hap_observer' },
    { agent: 'hap_agent', observer: 'postgres' },
    { agent: 'hap_observer', observer: 'hap_agent' },
  ]) {
    const log = newLog();
    let passwordReads = 0;
    await assert.rejects(
      readRun({
        requestId: RID,
        hapCommit: COMMIT,
        settings: SETTINGS,
        roles: bad,
        factory: fakeFactory(log),
        readPassword: () => {
          passwordReads += 1;
          return PASSWORD;
        },
      }),
      RoleRefusedError,
    );
    assert.equal(log.users.length, 0);
    assert.equal(passwordReads, 0);
  }
});

test('assertRoles accepts only the declared pair; rolesFromEnv defaults to it', () => {
  assert.doesNotThrow(() => assertRoles(ROLES));
  assert.throws(() => assertRoles({ agent: 'hap_executor', observer: 'hap_observer' }), RoleRefusedError);
  assert.deepEqual(rolesFromEnv({}), ROLES);
  assert.deepEqual(rolesFromEnv({ HAP_BRIDGE_AGENT_ROLE: 'hap_executor' }), { agent: 'hap_executor', observer: 'hap_observer' });
});

test('readRun: a connection error never carries the password', async () => {
  const log = newLog();
  const boom = new Error(`password authentication failed; password=${PASSWORD}; /secret/dir/hap_agent`);
  await assert.rejects(
    readRun({ requestId: RID, hapCommit: COMMIT, settings: SETTINGS, roles: ROLES, factory: fakeFactory(log, { connectError: boom }), readPassword: okPassword }),
    (err: unknown) => {
      assert.ok(err instanceof ReadRunError);
      assert.ok(!err.message.includes(PASSWORD));
      assert.ok(!err.message.includes('/secret/dir'));
      assert.ok(err.cause === undefined || !String((err.cause as Error).message).includes(PASSWORD));
      return true;
    },
  );
  assert.equal(log.ended.length, 1, 'the client is ended after a failed connect');
});

test('readRun: an unknown request is RequestNotFoundError', async () => {
  const log = newLog();
  await assert.rejects(
    readRun({ requestId: RID, hapCommit: COMMIT, settings: SETTINGS, roles: ROLES, factory: fakeFactory(log, { noRequest: true }), readPassword: okPassword }),
    RequestNotFoundError,
  );
});

test('readRun: record files are canonical JSON with the declared names and content', async () => {
  const log = newLog();
  const rec = await readRun({ requestId: RID, hapCommit: COMMIT, settings: SETTINGS, roles: ROLES, factory: fakeFactory(log), readPassword: okPassword });
  const get = (n: string): string => Buffer.from(rec.files.find((f) => f.name === n)?.content ?? []).toString('utf8');
  assert.deepEqual(rec.files.map((f) => f.name).sort(), ['export_meta.json', 'invocation_history.json', 'request.json', 'resource_snapshot.json']);
  assert.equal(get('invocation_history.json'), '[]');
  assert.equal(
    get('export_meta.json'),
    `{"exported_at":"2026-11-30T10:05:00.123456Z","hap_commit":"${COMMIT}","hap_roles":["hap_agent","hap_observer"],"request_id":"${RID}"}`,
  );
  assert.equal(
    get('resource_snapshot.json'),
    '[{"counter_name":"A","counter_value":"1","updated_at":"2026-11-30T10:00:05.5Z"},{"counter_name":"B","counter_value":"0","updated_at":"2026-11-30T09:00:00Z"}]',
  );
  assert.equal(
    get('request.json'),
    `{"created_at":"2026-11-30T10:00:00.000001Z","expires_at":"2026-11-30T10:01:30.000001Z","operation":"increment","outcome":"executed","params":{"amount":1},"request_id":"${RID}","result":null,"status":"executed","target":"A","updated_at":"2026-11-30T10:00:05.500000Z"}`,
  );
  for (const f of rec.files) assert.ok(!Buffer.from(f.content).toString('utf8').includes(PASSWORD));
});

test('readPassword: removes one trailing newline only, rejects bad role names and empty files', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tb1-secret-'));
  try {
    fs.writeFileSync(path.join(dir, 'hap_agent'), 'pw\n\n');
    fs.writeFileSync(path.join(dir, 'hap_observer'), 'pw2\r\n');
    fs.writeFileSync(path.join(dir, 'empty'), '\n');
    assert.equal(readPassword(dir, 'hap_agent'), 'pw\n');
    assert.equal(readPassword(dir, 'hap_observer'), 'pw2');
    assert.throws(() => readPassword(dir, 'empty'), /empty/);
    assert.throws(() => readPassword(dir, '../hap_agent'), /Invalid role/);
    assert.throws(() => readPassword(dir, 'missing'), (e: unknown) => e instanceof Error && !e.message.includes(dir));
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('writeRecord: writes the four files and manifest.json; refuses a non-empty directory', async () => {
  const log = newLog();
  const rec = await readRun({ requestId: RID, hapCommit: COMMIT, settings: SETTINGS, roles: ROLES, factory: fakeFactory(log), readPassword: okPassword });
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'tb1-rec-'));
  try {
    const out = path.join(base, 'rec');
    const manifest = writeRecord(rec, out);
    assert.deepEqual(fs.readdirSync(out).sort(), ['export_meta.json', 'invocation_history.json', 'manifest.json', 'request.json', 'resource_snapshot.json']);
    assert.equal(manifest.files.length, 4);
    assert.throws(() => writeRecord(rec, out));
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
  }
});
