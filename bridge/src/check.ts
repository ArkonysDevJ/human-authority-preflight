// SPDX-License-Identifier: AGPL-3.0-or-later
// Offline check of a record against an evidence package. It uses copies only: no PostgreSQL,
// no network, no pepper. Every check runs, so the output shows which layer broke.

import * as fs from 'node:fs';
import * as path from 'node:path';
import { verifyOffline } from 'tamper-evident-agent-recorder/dist/src/verify/verify.js';
import { EXIT } from './cli.js';
import type { CheckArgs, CliIo } from './cli.js';
import { MANIFEST_FILE_NAME, callIdFor, incorporationDigest, incorporationObject, manifestBytes, manifestDigest, verifyRecordFiles } from './manifest.js';
import type { Manifest } from './manifest.js';
import { ConfigError } from './read-run.js';

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const TOOL_NAME = 'import_run_manifest';
const PACKAGE_TSA_ROOTS_NAME = 'tsa_roots.pem';

interface Outcome {
  readonly ok: boolean;
  readonly line: string;
}

const pass = (name: string, detail: string): Outcome => ({ ok: true, line: `PASS ${name} ${detail}` });
const fail = (name: string, detail: string): Outcome => ({ ok: false, line: `FAIL ${name} ${detail}` });

function readManifest(recordDir: string): Manifest | null {
  try {
    const raw = fs.readFileSync(path.join(recordDir, MANIFEST_FILE_NAME));
    const m = JSON.parse(raw.toString('utf8')) as Manifest;
    return manifestBytes(m).equals(raw) && m.schema === 'HAP/manifest/v1' && Array.isArray(m.files) ? m : null;
  } catch {
    return null;
  }
}

function readRecordFiles(recordDir: string): Map<string, Uint8Array> {
  const files = new Map<string, Uint8Array>();
  for (const e of fs.readdirSync(recordDir, { withFileTypes: true })) {
    if (e.name === MANIFEST_FILE_NAME) continue;
    if (e.isFile()) files.set(e.name, fs.readFileSync(path.join(recordDir, e.name)));
    else files.set(e.name, new Uint8Array(0));
  }
  return files;
}

interface ToolResultMatch {
  readonly seq: number;
}

function findToolResult(logPath: string, manifest: Manifest, callId: string, expectedDigest: string): ToolResultMatch | string {
  let text: string;
  try {
    text = fs.readFileSync(logPath, 'utf8');
  } catch {
    return 'events.jsonl is missing';
  }
  let call = false;
  let result: ToolResultMatch | null = null;
  let resultProblem = 'no tool_result for the import call';
  for (const line of text.split('\n')) {
    if (line === '') continue;
    let block: { seq?: number; payload?: Record<string, unknown> };
    try {
      block = (JSON.parse(line) as { block: typeof block }).block;
    } catch {
      return 'events.jsonl has a line that is not JSON';
    }
    const p = block.payload;
    if (p === undefined || p['call_id'] !== callId) continue;
    if (p['event_type'] === 'tool_call') {
      call = p['tool_name'] === TOOL_NAME && p['task_id'] === manifest.request_id;
    }
    if (p['event_type'] === 'tool_result') {
      if (p['task_id'] !== manifest.request_id || p['error_type'] !== null) resultProblem = 'tool_result is for another task or reports an error';
      else if (p['result_digest'] !== expectedDigest) resultProblem = 'result_digest does not match the incorporation object';
      else if (typeof block.seq === 'number') result = { seq: block.seq };
    }
  }
  if (!call) return 'no tool_call for the import call';
  return result ?? resultProblem;
}

export async function runCheck(args: CheckArgs, _env: NodeJS.ProcessEnv, io: CliIo): Promise<number> {
  for (const dir of [args.recordDir, args.packageDir]) {
    if (!fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) throw new ConfigError('a directory given to check does not exist');
  }
  const outcomes: Outcome[] = [];
  const extra: string[] = [];

  // 1. Record files against manifest.json.
  const manifest = readManifest(args.recordDir);
  if (manifest === null) {
    outcomes.push(fail('manifest', 'manifest.json is missing, not canonical or not HAP/manifest/v1'));
  } else {
    const bad = verifyRecordFiles(manifest, readRecordFiles(args.recordDir));
    outcomes.push(bad === null ? pass('record_files', `${String(manifest.files.length)} files match manifest.json`) : fail('record_files', bad));
  }

  // 2. Recomputed digests.
  let callId = '';
  let incDigest = '';
  if (manifest !== null) {
    const digest = manifestDigest(manifest);
    callId = callIdFor(digest);
    incDigest = incorporationDigest(incorporationObject(manifest.request_id, digest, manifest.files.length));
    outcomes.push(UUID_RE.test(manifest.request_id) ? pass('manifest_digest', digest) : fail('manifest_digest', 'request_id is not a UUID'));
    outcomes.push(pass('incorporation_digest', incDigest));
  }

  // 3. The matching tool_result in the package.
  const logPath = path.join(args.packageDir, 'events.jsonl');
  let importSeq: number | null = null;
  if (manifest !== null) {
    const match = findToolResult(logPath, manifest, callId, incDigest);
    if (typeof match === 'string') outcomes.push(fail('tool_result', match));
    else {
      importSeq = match.seq;
      outcomes.push(pass('tool_result', `seq=${String(match.seq)} call_id=${callId}`));
    }
  }

  // 4. TEAR offline verification of the package.
  const chainDirs = fs
    .readdirSync(args.packageDir, { withFileTypes: true })
    .filter((e) => e.isDirectory() && UUID_RE.test(e.name))
    .map((e) => e.name);
  let tearStdout = '';
  if (chainDirs.length !== 1) {
    outcomes.push(fail('tear_verify', 'the package must hold exactly one chain directory'));
  } else {
    const r = verifyOffline({
      logPath,
      checkpointsPath: path.join(args.packageDir, chainDirs[0] as string),
      bundlePath: path.join(args.packageDir, PACKAGE_TSA_ROOTS_NAME),
    });
    tearStdout = r.stdout;
    outcomes.push(r.exitCode === 0 ? pass('tear_verify', 'exit=0') : fail('tear_verify', `exit=${String(r.exitCode)}`));
    extra.push(...r.stdout.split('\n').filter((l) => l !== ''));
    if (r.stderr !== '') outcomes.push(fail('tear_verify', 'verifier reported an internal problem'));
  }

  // 5. Coverage of the import by the anchored prefix.
  const anchored = /^VERIFIED_ANCHORED 0\.\.([0-9]+)$/m.exec(tearStdout);
  const seqText = importSeq === null ? 'unknown' : String(importSeq);
  const covered = anchored !== null && importSeq !== null && importSeq <= Number(anchored[1]);

  for (const o of outcomes) io.out(o.line);
  for (const l of extra) io.out(l);
  io.out(covered ? `IMPORT_ANCHORED seq=${seqText} range=0..${String(anchored?.[1])}` : `IMPORT_NOT_ANCHORED seq=${seqText}`);

  const firstFailure = outcomes.find((o) => !o.ok);
  if (firstFailure === undefined) {
    io.out('CHECK_OK');
    return EXIT.OK;
  }
  io.out(`CHECK_FAILED ${firstFailure.line}`);
  return EXIT.CHECK_FAILED;
}
