// SPDX-License-Identifier: AGPL-3.0-or-later
// N1. Import and seal flows with fake TEAR operations injected at the TearOps seam.
// The real provisioning functions cannot run on Windows (ext4, PostgreSQL 16): N2 covers them.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { afterEach, beforeEach, test } from 'node:test';
import { TearError } from 'tamper-evident-agent-recorder/dist/src/errors.js';
import { EXIT } from '../../src/cli.js';
import type { CliIo } from '../../src/cli.js';
import { importFlow, loadRecord, sealFlow } from '../../src/flows.js';
import type { FoundImport, TearOps } from '../../src/flows.js';
import { buildManifest, manifestBytes } from '../../src/manifest.js';

const RID = '3f2b8c1e-5a47-4d9e-9b6a-0c1d2e3f4a5b';
const CHAIN_ID = '0f7c2f0e-6d0e-4a55-8f0b-2f4f6f7a9b10';

let base = '';
let recordDir = '';
let chainFile = '';
let env: NodeJS.ProcessEnv = {};

beforeEach(() => {
  base = fs.mkdtempSync(path.join(os.tmpdir(), 'tb1-flow-'));
  recordDir = path.join(base, 'record');
  chainFile = path.join(base, 'chain.json');
  fs.mkdirSync(recordDir);
  const files = [
    { name: 'request.json', content: new Uint8Array(Buffer.from('{"status":"approved"}')) },
    { name: 'invocation_history.json', content: new Uint8Array(Buffer.from('[]')) },
  ];
  for (const f of files) fs.writeFileSync(path.join(recordDir, f.name), f.content);
  fs.writeFileSync(path.join(recordDir, 'manifest.json'), manifestBytes(buildManifest(RID, files)));
  fs.writeFileSync(path.join(base, 'tsa_roots.pem'), 'not a real bundle');
  env = {
    BRIDGE_PEPPER_ID: 'tb1-n1',
    BRIDGE_CHECKPOINTS_ROOT: path.join(base, 'checkpoints'),
    BRIDGE_CHAIN_ID: CHAIN_ID,
    BRIDGE_TSA_ROOTS: path.join(base, 'tsa_roots.pem'),
  };
});

afterEach(() => {
  fs.rmSync(base, { recursive: true, force: true });
});

function io(): { io: CliIo; out: string[]; err: string[] } {
  const out: string[] = [];
  const err: string[] = [];
  return { io: { out: (l) => out.push(l), err: (l) => err.push(l) }, out, err };
}

interface Spy {
  calls: string[];
  provisionArgs: unknown[][];
  ops: TearOps;
}

/** A fake TEAR: nothing is imported until appendImport runs, then the lookup sees the result. */
function spy(overrides: Partial<TearOps> = {}): Spy {
  const calls: string[] = [];
  const provisionArgs: unknown[][] = [];
  const digest = loadRecord(recordDir).incorporationDigest;
  let imported = false;
  const ops: TearOps = {
    provisionSchema: async (pg) => {
      calls.push('provisionSchema');
      provisionArgs.push([pg]);
      assert.ok(fs.existsSync(chainFile), 'chain.json is written before provisioning');
    },
    provisionNamespace: (root, chainId) => {
      calls.push('provisionNamespace');
      provisionArgs.push([root, chainId]);
      return path.join(root, chainId);
    },
    findImport: async (): Promise<FoundImport> => {
      calls.push('findImport');
      return imported ? { toolCallSeq: 1, toolResult: { seq: 2, resultDigest: digest, errorType: null } } : { toolCallSeq: null, toolResult: null };
    },
    appendImport: async () => {
      calls.push('appendImport');
      imported = true;
    },
    sealChain: async () => {
      calls.push('sealChain');
      return { result: 'CLOSED_NO_ANCHOR', branch: 'B0', record: { result: 'CLOSED_NO_ANCHOR', branch: 'B0' } };
    },
    buildPackage: async (_config, outDir) => {
      calls.push('buildPackage');
      fs.mkdirSync(outDir, { recursive: true });
      return { rows: 3, anchors: 0 };
    },
    ...overrides,
  };
  return { calls, provisionArgs, ops };
}

const PROVISIONING = ['provisionSchema', 'provisionNamespace'];

test('new chain: chain.json, then schema, then namespace, then start, and the provisioned line', async () => {
  const s = spy();
  const h = io();
  const code = await importFlow({ recordDir, chainFile }, env, h.io, s.ops);
  assert.equal(code, EXIT.OK, h.err.join('\n'));
  const start = s.calls.indexOf('appendImport');
  assert.deepEqual(s.calls.slice(0, start + 1).filter((c) => c !== 'findImport'), ['provisionSchema', 'provisionNamespace', 'appendImport']);
  assert.ok(s.calls.indexOf('provisionSchema') < s.calls.indexOf('findImport'), 'the lookup runs only after the schema exists');
  assert.deepEqual(s.provisionArgs[0], [{}]);
  assert.deepEqual(s.provisionArgs[1], [path.resolve(env['BRIDGE_CHECKPOINTS_ROOT'] as string), CHAIN_ID]);
  const provisioned = h.out.indexOf(`provisioned chain_id=${CHAIN_ID}`);
  const imported = h.out.findIndex((l) => l.startsWith('imported '));
  assert.ok(provisioned >= 0, h.out.join('\n'));
  assert.ok(provisioned < imported);
});

test('new chain: provisioning that fails stops before start', async () => {
  const s = spy({
    provisionNamespace: () => {
      throw new TearError('FILESYSTEM_UNSUPPORTED', 'x');
    },
  });
  const h = io();
  const code = await importFlow({ recordDir, chainFile }, env, h.io, s.ops);
  assert.equal(code, EXIT.INTERNAL);
  assert.ok(!s.calls.includes('appendImport'));
  assert.ok(h.err.join('\n').includes('FILESYSTEM_UNSUPPORTED'));
});

test('existing chain.json: neither provisioning function is called, and no provisioned line', async () => {
  const first = spy();
  assert.equal(await importFlow({ recordDir, chainFile }, env, io().io, first.ops), EXIT.OK);
  assert.ok(fs.existsSync(chainFile));

  const second = spy();
  const h = io();
  const code = await importFlow({ recordDir, chainFile }, env, h.io, second.ops);
  assert.equal(code, EXIT.OK, h.err.join('\n'));
  assert.deepEqual(second.calls.filter((c) => PROVISIONING.includes(c)), []);
  assert.ok(!h.out.some((l) => l.startsWith('provisioned')));
});

test('existing chain: NAMESPACE_NOT_PROVISIONED from start is reported with exit 3 and the code', async () => {
  assert.equal(await importFlow({ recordDir, chainFile }, env, io().io, spy().ops), EXIT.OK);

  const s = spy({
    appendImport: async () => {
      throw new TearError('NAMESPACE_NOT_PROVISIONED', '/some/checkpoints/path');
    },
  });
  const h = io();
  const code = await importFlow({ recordDir, chainFile }, env, h.io, s.ops);
  assert.equal(code, EXIT.INTERNAL);
  assert.ok(h.err.join('\n').includes('NAMESPACE_NOT_PROVISIONED'));
  assert.ok(!h.err.join('\n').includes('/some/checkpoints/path'), 'no path in the message');
  assert.deepEqual(s.calls.filter((c) => PROVISIONING.includes(c)), [], 'a missing namespace is never recreated');
});

test('existing chain: a 42P01 from the lookup is an error (exit 3), not an absent import', async () => {
  assert.equal(await importFlow({ recordDir, chainFile }, env, io().io, spy().ops), EXIT.OK);

  const s = spy({
    findImport: async () => {
      throw Object.assign(new Error('relation "tear_events" does not exist'), { code: '42P01' });
    },
  });
  const h = io();
  const code = await importFlow({ recordDir, chainFile }, env, h.io, s.ops);
  assert.equal(code, EXIT.INTERNAL);
  assert.ok(h.err.join('\n').includes('42P01'));
  assert.ok(!h.err.join('\n').includes('tear_events'), 'no database detail beyond the SQLSTATE');
  assert.ok(!s.calls.includes('appendImport'), 'nothing is appended after a lookup error');
  assert.deepEqual(h.out, []);
});

test('seal calls no provisioning function', async () => {
  assert.equal(await importFlow({ recordDir, chainFile }, env, io().io, spy().ops), EXIT.OK);

  const s = spy();
  const h = io();
  const outDir = path.join(base, 'package');
  const code = await sealFlow({ chainFile, outDir }, env, h.io, s.ops);
  assert.equal(code, EXIT.OK, h.err.join('\n'));
  assert.deepEqual(s.calls, ['sealChain', 'buildPackage']);
  assert.ok(fs.existsSync(path.join(outDir, 'seal.json')));
  assert.ok(fs.existsSync(path.join(outDir, 'tsa_roots.pem')));
  assert.ok(fs.existsSync(path.join(base, 'seal.json')));
});

test('seal with a missing chain.json is bad input and provisions nothing', async () => {
  const s = spy();
  await assert.rejects(sealFlow({ chainFile: path.join(base, 'nope.json'), outDir: path.join(base, 'p') }, env, io().io, s.ops), /chain file/);
  assert.deepEqual(s.calls, []);
});
