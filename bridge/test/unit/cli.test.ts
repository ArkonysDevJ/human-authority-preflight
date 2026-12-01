// SPDX-License-Identifier: AGPL-3.0-or-later
// N1. CLI argument handling. The commands are replaced by recorders, so nothing connects.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { test } from 'node:test';
import { EXIT, run } from '../../src/cli.js';
import type { CliDeps, CliIo } from '../../src/cli.js';
import { RoleRefusedError } from '../../src/read-run.js';

const RID = '3f2b8c1e-5a47-4d9e-9b6a-0c1d2e3f4a5b';
const COMMIT = '0123456789abcdef0123456789abcdef01234567';

function harness(): { io: CliIo; lines: string[]; calls: string[]; deps: CliDeps } {
  const lines: string[] = [];
  const calls: string[] = [];
  return {
    io: { out: (l) => lines.push(l), err: (l) => lines.push(l) },
    lines,
    calls,
    deps: {
      exportRecord: async () => (calls.push('export'), 0),
      importRecord: async () => (calls.push('import'), 0),
      sealChain: async () => (calls.push('seal'), 0),
      checkPackage: async () => (calls.push('check'), 0),
    },
  };
}

function tmp(): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'tb1-cli-'));
}

test('export: a valid command line reaches the export with parsed arguments', async () => {
  const h = harness();
  const base = tmp();
  try {
    const out = path.join(base, 'rec');
    let seen: unknown;
    h.deps.exportRecord = async (a) => ((seen = a), 0);
    const code = await run(['export', '--request', RID, '--hap-commit', COMMIT, '--out', out], {}, h.io, h.deps);
    assert.equal(code, EXIT.OK);
    assert.deepEqual(seen, { requestId: RID, hapCommit: COMMIT, outDir: out });
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
  }
});

test('export: a missing request id is refused with exit 2 and nothing runs', async () => {
  const h = harness();
  const code = await run(['export', '--hap-commit', COMMIT, '--out', path.join(os.tmpdir(), 'tb1-none')], {}, h.io, h.deps);
  assert.equal(code, EXIT.BAD_INPUT);
  assert.deepEqual(h.calls, []);
});

test('export: malformed request ids are refused (not a uuid, upper case, injection text)', async () => {
  for (const bad of ['not-a-uuid', RID.toUpperCase(), `${RID}; DROP TABLE hap.requests`, '', '3f2b8c1e5a474d9e9b6a0c1d2e3f4a5b']) {
    const h = harness();
    const code = await run(['export', '--request', bad, '--hap-commit', COMMIT, '--out', path.join(os.tmpdir(), 'tb1-none')], {}, h.io, h.deps);
    assert.equal(code, EXIT.BAD_INPUT, `request ${JSON.stringify(bad)}`);
    assert.deepEqual(h.calls, []);
  }
});

test('export: a malformed HAP commit is refused', async () => {
  for (const bad of ['abc', 'Z'.repeat(40), COMMIT.toUpperCase()]) {
    const h = harness();
    const code = await run(['export', '--request', RID, '--hap-commit', bad, '--out', path.join(os.tmpdir(), 'tb1-none')], {}, h.io, h.deps);
    assert.equal(code, EXIT.BAD_INPUT);
    assert.deepEqual(h.calls, []);
  }
});

test('export: a non-empty output directory is refused; an empty one is accepted', async () => {
  const base = tmp();
  try {
    fs.writeFileSync(path.join(base, 'old.json'), '{}');
    const h = harness();
    assert.equal(await run(['export', '--request', RID, '--hap-commit', COMMIT, '--out', base], {}, h.io, h.deps), EXIT.BAD_INPUT);
    assert.deepEqual(h.calls, []);
    const empty = path.join(base, 'empty');
    fs.mkdirSync(empty);
    const h2 = harness();
    assert.equal(await run(['export', '--request', RID, '--hap-commit', COMMIT, '--out', empty], {}, h2.io, h2.deps), EXIT.OK);
    assert.deepEqual(h2.calls, ['export']);
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
  }
});

test('a pepper passed as an argument is refused, and its value is never echoed', async () => {
  const secret = 'ab'.repeat(32);
  const forms: string[][] = [
    ['import', '--record', 'r', '--chain', 'c.json', '--pepper', secret],
    ['import', '--record', 'r', '--chain', 'c.json', `--pepper=${secret}`],
    ['import', '--record', 'r', '--chain', 'c.json', '--hmac-pepper', secret],
    ['seal', '--chain', 'c.json', '--out', 'p', '--TEAR_HMAC_PEPPER', secret],
  ];
  for (const argv of forms) {
    const h = harness();
    const code = await run(argv, {}, h.io, h.deps);
    assert.equal(code, EXIT.BAD_INPUT, argv.join(' '));
    assert.deepEqual(h.calls, []);
    assert.ok(!h.lines.join('\n').includes(secret));
  }
});

test('unknown command, unknown flag and repeated flag are refused with exit 2', async () => {
  for (const argv of [
    [],
    ['frobnicate'],
    ['check', '--record', 'a', '--package', 'b', '--extra', 'x'],
    ['check', '--record', 'a', '--record', 'b', '--package', 'c'],
    ['check', '--record', 'a'],
  ]) {
    const h = harness();
    assert.equal(await run(argv, {}, h.io, h.deps), EXIT.BAD_INPUT, JSON.stringify(argv));
    assert.deepEqual(h.calls, []);
  }
});

test('import, seal and check dispatch to their commands with parsed arguments', async () => {
  const h = harness();
  const seen: unknown[] = [];
  h.deps.importRecord = async (a) => (seen.push(a), 0);
  h.deps.sealChain = async (a) => (seen.push(a), 0);
  h.deps.checkPackage = async (a) => (seen.push(a), 1);
  assert.equal(await run(['import', '--record', 'r', '--chain', 'c.json'], {}, h.io, h.deps), 0);
  assert.equal(await run(['seal', '--chain', 'c.json', '--out', 'pkg'], {}, h.io, h.deps), 0);
  assert.equal(await run(['check', '--record', 'r', '--package', 'pkg'], {}, h.io, h.deps), 1);
  assert.deepEqual(seen, [
    { recordDir: 'r', chainFile: 'c.json' },
    { chainFile: 'c.json', outDir: 'pkg' },
    { recordDir: 'r', packageDir: 'pkg' },
  ]);
});

test('a refused role maps to exit 2; any other failure maps to exit 3 without leaking its message', async () => {
  const h = harness();
  h.deps.exportRecord = async () => {
    throw new RoleRefusedError('role hap_executor is not allowed');
  };
  const base = tmp();
  try {
    const argv = ['export', '--request', RID, '--hap-commit', COMMIT, '--out', path.join(base, 'x')];
    assert.equal(await run(argv, {}, h.io, h.deps), EXIT.BAD_INPUT);
    h.deps.exportRecord = async () => {
      throw new Error('connect failed password=hunter2 at /var/secrets/hap_agent');
    };
    const h2 = harness();
    h2.deps.exportRecord = h.deps.exportRecord;
    assert.equal(await run(argv, {}, h2.io, h2.deps), EXIT.INTERNAL);
    const text = h2.lines.join('\n');
    assert.ok(!text.includes('hunter2'));
    assert.ok(!text.includes('/var/secrets'));
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
  }
});
