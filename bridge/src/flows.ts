// SPDX-License-Identifier: AGPL-3.0-or-later
// The import and seal flows, with every TEAR call behind the TearOps seam.
// This file does not import TEAR's writer, interceptor or lock modules (they need fs-ext),
// so N1 can load it and inject fakes at the same boundary the real functions use.

import * as fs from 'node:fs';
import * as path from 'node:path';
import type { ClientConfig } from 'pg';
import { TearError } from 'tamper-evident-agent-recorder/dist/src/errors.js';
import { ensureChainConfig, loadChainConfig } from './chain-config.js';
import type { ChainConfig } from './chain-config.js';
import { EXIT } from './cli.js';
import type { CliIo, ImportArgs, SealArgs } from './cli.js';
import { MANIFEST_FILE_NAME, callIdFor, incorporationDigest, incorporationObject, manifestBytes, manifestDigest, verifyRecordFiles } from './manifest.js';
import type { Manifest } from './manifest.js';
import { ConfigError } from './read-run.js';

/** Test hook for TB1-R5. Unset in production. */
export const KILL_HOOK_ENV = 'BRIDGE_TEST_KILL_AFTER_RESULT';
export const SEAL_FILE_NAME = 'seal.json';
export const PACKAGE_TSA_ROOTS_NAME = 'tsa_roots.pem';

/** An earlier import of this record is incomplete or disagrees. No blind retry. */
export class ImportConflictError extends Error {}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const SHA_RE = /^[0-9a-f]{64}$/;

export interface LoadedRecord {
  readonly manifest: Manifest;
  readonly digest: string;
  readonly callId: string;
  readonly incorporation: ReturnType<typeof incorporationObject>;
  readonly incorporationDigest: string;
}

export interface FoundImport {
  readonly toolCallSeq: number | null;
  readonly toolResult: { readonly seq: number; readonly resultDigest: string; readonly errorType: string | null } | null;
}

export interface SealOutcome {
  readonly result: string;
  readonly branch: string;
  /** Plain, serializable fields written to seal.json. */
  readonly record: Record<string, unknown>;
}

/** Every call that reaches TEAR or its PostgreSQL. The signatures of the two provisioning members are TEAR's own. */
export interface TearOps {
  provisionSchema(pg: ClientConfig): Promise<void>;
  provisionNamespace(checkpointsRoot: string, chainId: string): string;
  findImport(pg: ClientConfig, chainId: string, callId: string): Promise<FoundImport>;
  appendImport(config: ChainConfig, record: LoadedRecord, env: NodeJS.ProcessEnv): Promise<void>;
  sealChain(config: ChainConfig): Promise<SealOutcome>;
  buildPackage(config: ChainConfig, outDir: string): Promise<{ rows: number; anchors: number }>;
}

/** Reads manifest.json and the record files, and checks them against each other. */
export function loadRecord(recordDir: string): LoadedRecord {
  let raw: Buffer;
  let manifest: Manifest;
  try {
    raw = fs.readFileSync(path.join(recordDir, MANIFEST_FILE_NAME));
    manifest = JSON.parse(raw.toString('utf8')) as Manifest;
  } catch {
    throw new ConfigError('the record directory has no readable manifest.json');
  }
  if (
    manifest.schema !== 'HAP/manifest/v1' ||
    !UUID_RE.test(manifest.request_id) ||
    !Array.isArray(manifest.files) ||
    manifest.files.some((f) => typeof f.name !== 'string' || !SHA_RE.test(f.sha256) || !Number.isInteger(f.bytes))
  ) {
    throw new ConfigError('manifest.json does not have the HAP/manifest/v1 form');
  }
  if (!manifestBytes(manifest).equals(raw)) throw new ConfigError('manifest.json is not canonical');
  const files = new Map<string, Uint8Array>();
  for (const entry of fs.readdirSync(recordDir, { withFileTypes: true })) {
    if (entry.name === MANIFEST_FILE_NAME) continue;
    if (!entry.isFile()) throw new ConfigError('the record directory holds something that is not a file');
    files.set(entry.name, fs.readFileSync(path.join(recordDir, entry.name)));
  }
  const bad = verifyRecordFiles(manifest, files);
  if (bad !== null) throw new ConfigError(`record file does not match manifest.json: ${bad}`);
  const digest = manifestDigest(manifest);
  const incorporation = incorporationObject(manifest.request_id, digest, manifest.files.length);
  return { manifest, digest, callId: callIdFor(digest), incorporation, incorporationDigest: incorporationDigest(incorporation) };
}

/** A PostgreSQL SQLSTATE (five characters). Node error codes such as EPERM are not SQLSTATEs. */
function sqlstateOf(err: unknown): string | null {
  const code = (err as { code?: unknown } | null)?.code;
  return typeof code === 'string' && /^(?!E[A-Z]{4}$)[0-9A-Z]{5}$/.test(code) ? code : null;
}

function describe(found: FoundImport, expected: string): 'already_imported' | 'absent' | 'conflict' {
  if (found.toolCallSeq === null && found.toolResult === null) return 'absent';
  if (found.toolCallSeq === null || found.toolResult === null) return 'conflict';
  if (found.toolResult.errorType !== null || found.toolResult.resultDigest !== expected) return 'conflict';
  return 'already_imported';
}

export async function importFlow(args: ImportArgs, env: NodeJS.ProcessEnv, io: CliIo, ops: TearOps): Promise<number> {
  try {
    const record = loadRecord(args.recordDir);
    const { config, created } = ensureChainConfig(args.chainFile, env);
    if (created) {
      // A new chain is provisioned once, explicitly: TEAR's writer never creates the schema or the namespace.
      // An existing chain.json is never provisioned again, so a lost namespace is an error (TEAR Blueprint 5.1).
      await ops.provisionSchema({});
      ops.provisionNamespace(config.checkpointsRoot, config.chainId);
      io.out(`provisioned chain_id=${config.chainId}`);
    }

    const found = await ops.findImport({}, config.chainId, record.callId);
    const before = describe(found, record.incorporationDigest);
    if (before === 'conflict') {
      throw new ImportConflictError('an earlier import of this record is incomplete or has a different result; not retrying');
    }
    if (before === 'already_imported') {
      io.out(`already_imported call_id=${record.callId} seq=${String(found.toolResult?.seq)}`);
      return EXIT.OK;
    }

    await ops.appendImport(config, record, env);
    if (env[KILL_HOOK_ENV] === '1') process.kill(process.pid, 'SIGKILL');

    const after = await ops.findImport({}, config.chainId, record.callId);
    if (describe(after, record.incorporationDigest) !== 'already_imported') {
      throw new ImportConflictError('the import was written but could not be read back');
    }
    io.out(`imported call_id=${record.callId} seq=${String(after.toolResult?.seq)}`);
    return EXIT.OK;
  } catch (err) {
    if (err instanceof ImportConflictError) {
      io.err(`error: ${err.message}`);
      return EXIT.INTERNAL;
    }
    if (err instanceof TearError) {
      io.err(`error: TEAR refused the operation (${err.code})`);
      return err.code === 'PEPPER_MISSING' || err.code === 'PEPPER_INVALID' ? EXIT.BAD_INPUT : EXIT.INTERNAL;
    }
    const sqlstate = sqlstateOf(err);
    if (sqlstate !== null) {
      io.err(`error: TEAR database error (${sqlstate})`);
      return EXIT.INTERNAL;
    }
    throw err;
  }
}

export async function sealFlow(args: SealArgs, _env: NodeJS.ProcessEnv, io: CliIo, ops: TearOps): Promise<number> {
  const config = loadChainConfig(args.chainFile);
  try {
    const sealed = await ops.sealChain(config);
    const seal = `${JSON.stringify(sealed.record, null, 2)}\n`;
    fs.writeFileSync(path.join(path.dirname(path.resolve(args.chainFile)), SEAL_FILE_NAME), seal);
    const pkg = await ops.buildPackage(config, args.outDir);
    // Public files, so that check needs nothing but the package.
    fs.writeFileSync(path.join(args.outDir, SEAL_FILE_NAME), seal);
    fs.writeFileSync(path.join(args.outDir, PACKAGE_TSA_ROOTS_NAME), fs.readFileSync(config.tsaRootsPath));
    io.out(`sealed result=${sealed.result} branch=${sealed.branch} rows=${String(pkg.rows)} anchors=${String(pkg.anchors)} package=${args.outDir}`);
    return EXIT.OK;
  } catch (err) {
    if (err instanceof TearError) {
      io.err(`error: TEAR refused the operation (${err.code})`);
      return EXIT.INTERNAL;
    }
    throw err;
  }
}
