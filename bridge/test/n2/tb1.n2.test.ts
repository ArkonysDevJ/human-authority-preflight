// SPDX-License-Identifier: AGPL-3.0-or-later
// N2 ONLY. Written by the builder, run by the Núcleo (Linux, ext4, HAP PostgreSQL 17, TEAR PostgreSQL 16).
// Not part of `npm test` (which runs dist/test/unit only). Run with:
//   node --test --test-concurrency=1 "dist/test/n2/*.test.js"
//
// Environment supplied by the N2 harness:
//   HAP_DB_HOST HAP_DB_PORT HAP_DB_NAME HAP_SECRET_DIR   same convention as tests/integration/conftest.py
//   PGHOST PGUSER PGDATABASE (PGPASSWORD / PGPORT if needed)   TEAR's own PostgreSQL 16, never HAP's
//   BRIDGE_CHECKPOINTS_ROOT                              a directory on ext4
//   TB1_N2_REQUEST_ID                                    a request created and approved through HAP's public interface
//   TB1_N2_HAP_COMMIT                                    40 lowercase hex
// The pepper is a fresh random value per run, set here. Never written to disk.

import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { randomBytes, randomUUID } from 'node:crypto';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';

const CLI = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'src', 'cli.js');
const PEPPER = randomBytes(32).toString('hex');
const WORK = fs.mkdtempSync(path.join(os.tmpdir(), 'tb1-n2-'));

interface Result {
  code: number | null;
  signal: NodeJS.Signals | null;
  out: string;
  err: string;
}

function cli(args: string[], extraEnv: Record<string, string> = {}): Result {
  const r = spawnSync(process.execPath, [CLI, ...args], {
    encoding: 'utf8',
    env: { ...process.env, TEAR_HMAC_PEPPER: PEPPER, BRIDGE_PEPPER_ID: 'tb1-n2', BRIDGE_CHAIN_ID: randomUUID(), ...extraEnv },
  });
  return { code: r.status, signal: r.signal, out: r.stdout, err: r.stderr };
}

function required(name: string): string {
  const v = process.env[name];
  if (v === undefined || v === '') throw new Error(`${name} is required for N2`);
  return v;
}

const REQUEST_ID = (): string => required('TB1_N2_REQUEST_ID');
const HAP_COMMIT = (): string => required('TB1_N2_HAP_COMMIT');

/** export -> import -> seal; returns the paths. Each call uses a fresh chain id (BRIDGE_CHAIN_ID per CLI call is fixed by chain.json). */
function pipeline(name: string): { record: string; chain: string; pkg: string; chainEnv: Record<string, string> } {
  const dir = path.join(WORK, name);
  fs.mkdirSync(dir, { recursive: true });
  const record = path.join(dir, 'record');
  const chain = path.join(dir, 'chain.json');
  const pkg = path.join(dir, 'package');
  const chainEnv = { BRIDGE_CHAIN_ID: randomUUID() };
  const exp = cli(['export', '--request', REQUEST_ID(), '--hap-commit', HAP_COMMIT(), '--out', record], chainEnv);
  assert.equal(exp.code, 0, exp.err);
  const imp = cli(['import', '--record', record, '--chain', chain], chainEnv);
  assert.equal(imp.code, 0, imp.err);
  const seal = cli(['seal', '--chain', chain, '--out', pkg], chainEnv);
  assert.equal(seal.code, 0, seal.err);
  return { record, chain, pkg, chainEnv };
}

function flipFirstByte(file: string): void {
  const b = fs.readFileSync(file);
  b[0] = b[0] === 0x7b ? 0x5b : 0x7b;
  fs.writeFileSync(file, b);
}

function copyDir(from: string, to: string): void {
  fs.cpSync(from, to, { recursive: true });
}

before(() => {
  required('BRIDGE_CHECKPOINTS_ROOT');
});

after(() => {
  fs.rmSync(WORK, { recursive: true, force: true });
});

test('TB1-R1: export -> import -> seal -> check ends in CHECK_OK with a matching tool_result digest', () => {
  const p = pipeline('r1');
  const chk = cli(['check', '--record', p.record, '--package', p.pkg], p.chainEnv);
  assert.equal(chk.code, 0, chk.out + chk.err);
  assert.match(chk.out, /^CHECK_OK$/m);
  assert.match(chk.out, /PASS tool_result/);
  assert.match(chk.out, /IMPORT_(NOT_)?ANCHORED/);
  assert.ok(!chk.out.includes(PEPPER) && !chk.err.includes(PEPPER));
});

test('TB1-R2: one changed byte in a copied record file fails check naming that file; TEAR verification still passes', () => {
  const p = pipeline('r2');
  const copy = path.join(WORK, 'r2', 'record-copy');
  copyDir(p.record, copy);
  flipFirstByte(path.join(copy, 'request.json'));
  const chk = cli(['check', '--record', copy, '--package', p.pkg], p.chainEnv);
  assert.equal(chk.code, 1);
  assert.match(chk.out, /FAIL record_files request\.json/);
  assert.match(chk.out, /PASS tear_verify/);
  assert.doesNotMatch(chk.out, /^CHECK_OK$/m);
});

test('TB1-R3: one changed byte in the copied events.jsonl fails check through TEAR (HASH_MISMATCH)', () => {
  const p = pipeline('r3');
  const copy = path.join(WORK, 'r3', 'package-copy');
  copyDir(p.pkg, copy);
  const log = path.join(copy, 'events.jsonl');
  const text = fs.readFileSync(log, 'utf8').split('\n');
  // Change one character inside the block of the last event without touching its entry_hash.
  const i = text.length - 2;
  text[i] = text[i]!.replace(/"ts":"(\d{4})/, (_m, y: string) => `"ts":"${String(Number(y) + 1)}`);
  fs.writeFileSync(log, text.join('\n'));
  const chk = cli(['check', '--record', p.record, '--package', copy], p.chainEnv);
  assert.equal(chk.code, 1);
  assert.match(chk.out, /FAIL tear_verify/);
  assert.match(chk.out, /HASH_MISMATCH|BLOCK_|ENTRY_HASH|CANONICAL/);
});

test('TB1-R4: importing twice reports already_imported and leaves the chain length unchanged', () => {
  const dir = path.join(WORK, 'r4');
  fs.mkdirSync(dir, { recursive: true });
  const record = path.join(dir, 'record');
  const chain = path.join(dir, 'chain.json');
  const env = { BRIDGE_CHAIN_ID: randomUUID() };
  assert.equal(cli(['export', '--request', REQUEST_ID(), '--hap-commit', HAP_COMMIT(), '--out', record], env).code, 0);
  const first = cli(['import', '--record', record, '--chain', chain], env);
  assert.equal(first.code, 0, first.err);
  assert.match(first.out, /^imported /m);
  const second = cli(['import', '--record', record, '--chain', chain], env);
  assert.equal(second.code, 0, second.err);
  assert.match(second.out, /^already_imported /m);
  assert.equal(seqOf(first.out), seqOf(second.out));
});

test('TB1-R5: lost acknowledgement. The importer is killed after tool_result commits; a rerun reports already_imported', () => {
  const dir = path.join(WORK, 'r5');
  fs.mkdirSync(dir, { recursive: true });
  const record = path.join(dir, 'record');
  const chain = path.join(dir, 'chain.json');
  const env = { BRIDGE_CHAIN_ID: randomUUID() };
  assert.equal(cli(['export', '--request', REQUEST_ID(), '--hap-commit', HAP_COMMIT(), '--out', record], env).code, 0);
  const killed = cli(['import', '--record', record, '--chain', chain], { ...env, BRIDGE_TEST_KILL_AFTER_RESULT: '1' });
  // The first import must have died because of the test hook (SIGKILL), not for another reason.
  assert.equal(killed.signal, 'SIGKILL', `the importer was not ended by the hook: code=${String(killed.code)}` + killed.err);
  assert.doesNotMatch(killed.out, /^imported /m, 'the importer must not report success');
  // Rerun without HAP credentials: the record directory is all it needs.
  const rerun = cli(['import', '--record', record, '--chain', chain], { ...env, HAP_SECRET_DIR: path.join(dir, 'does-not-exist'), HAP_DB_HOST: 'unreachable.invalid' });
  assert.equal(rerun.code, 0, rerun.err);
  assert.match(rerun.out, /^already_imported /m);
});

test('TB1-R6: a different record for the same request_id has a different call id and is appended as a new import', () => {
  const dir = path.join(WORK, 'r6');
  fs.mkdirSync(dir, { recursive: true });
  const recordA = path.join(dir, 'a');
  const recordB = path.join(dir, 'b');
  const chain = path.join(dir, 'chain.json');
  const env = { BRIDGE_CHAIN_ID: randomUUID() };
  assert.equal(cli(['export', '--request', REQUEST_ID(), '--hap-commit', HAP_COMMIT(), '--out', recordA], env).code, 0);
  // Same request_id, different content: the HAP commit recorded in export_meta.json differs.
  assert.equal(cli(['export', '--request', REQUEST_ID(), '--hap-commit', 'f'.repeat(40), '--out', recordB], env).code, 0);
  const a = cli(['import', '--record', recordA, '--chain', chain], env);
  const b = cli(['import', '--record', recordB, '--chain', chain], env);
  assert.equal(a.code, 0, a.err);
  assert.equal(b.code, 0, b.err);
  assert.match(a.out, /^imported call_id=(\S+)/m);
  assert.match(b.out, /^imported call_id=(\S+)/m);
  assert.notEqual(/call_id=(\S+)/.exec(a.out)?.[1], /call_id=(\S+)/.exec(b.out)?.[1]);
  assert.doesNotMatch(b.out, /already_imported/);
});

test('TB1-R7: hap_executor configured as the HAP user is refused before connecting', () => {
  const out = path.join(WORK, 'r7', 'record');
  const r = cli(['export', '--request', REQUEST_ID(), '--hap-commit', HAP_COMMIT(), '--out', out], {
    HAP_BRIDGE_AGENT_ROLE: 'hap_executor',
    HAP_DB_HOST: 'unreachable.invalid',
  });
  assert.equal(r.code, 2);
  assert.match(r.err + r.out, /not allowed|refused/i);
  assert.ok(!fs.existsSync(out) || fs.readdirSync(out).length === 0);
});

function seqOf(stdout: string): string | undefined {
  return /seq=(\d+)/.exec(stdout)?.[1];
}
