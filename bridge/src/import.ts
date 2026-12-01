// SPDX-License-Identifier: AGPL-3.0-or-later
// Imports the manifest of one record into a TEAR chain through the Interceptor, idempotently.
// Verified by N2 only: it needs TEAR's PostgreSQL 16 and ext4.

import * as fs from 'node:fs';
import * as path from 'node:path';
import pg from 'pg';
import { LOAD_EVENTS_SQL, checkSqlRow } from 'tamper-evident-agent-recorder/dist/src/chain/sql-rows.js';
import type { SqlEventRow } from 'tamper-evident-agent-recorder/dist/src/chain/sql-rows.js';
import { TearError } from 'tamper-evident-agent-recorder/dist/src/errors.js';
import { Interceptor } from 'tamper-evident-agent-recorder/dist/src/interceptor/interceptor.js';
import type { ChainConfig } from './chain-config.js';
import { ensureChainConfig } from './chain-config.js';
import { EXIT } from './cli.js';
import type { CliIo, ImportArgs } from './cli.js';
import { MANIFEST_FILE_NAME, callIdFor, incorporationDigest, incorporationObject, manifestBytes, manifestDigest, verifyRecordFiles } from './manifest.js';
import type { Manifest } from './manifest.js';
import { ConfigError } from './read-run.js';

export const TOOL_NAME = 'import_run_manifest';
/** Test hook for TB1-R5. Unset in production. */
export const KILL_HOOK_ENV = 'BRIDGE_TEST_KILL_AFTER_RESULT';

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

export interface FoundImport {
  readonly toolCallSeq: number | null;
  readonly toolResult: { readonly seq: number; readonly resultDigest: string; readonly errorType: string | null } | null;
}

/**
 * The only direct query on TEAR tables (design.md). It uses TEAR's own LOAD_EVENTS_SQL and
 * checkSqlRow, one REPEATABLE READ READ ONLY transaction, and reads event_type, call_id, seq,
 * result_digest and error_type. A missing tear_events table (42P01) means an empty chain.
 */
export async function findImport(pgConfig: pg.ClientConfig, chainId: string, callId: string): Promise<FoundImport> {
  const client = new pg.Client(pgConfig);
  await client.connect();
  let rows: SqlEventRow[] = [];
  try {
    await client.query('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY');
    try {
      rows = (await client.query<SqlEventRow & Record<string, unknown>>(LOAD_EVENTS_SQL, [chainId])).rows;
    } catch (err) {
      if ((err as { code?: string }).code !== '42P01') throw err;
    }
    await client.query('COMMIT').catch(() => undefined);
  } finally {
    await client.end();
  }
  let toolCallSeq: number | null = null;
  let toolResult: FoundImport['toolResult'] = null;
  for (const row of rows) {
    const checked = checkSqlRow(row);
    if (!checked.ok) throw new TearError('RECONCILIATION_STATE_INCONSISTENT', 'a chain row failed validation');
    const p = checked.block.payload;
    if (p['call_id'] !== callId) continue;
    if (p['event_type'] === 'tool_call') toolCallSeq = checked.block.seq;
    if (p['event_type'] === 'tool_result') {
      toolResult = {
        seq: checked.block.seq,
        resultDigest: String(p['result_digest']),
        errorType: typeof p['error_type'] === 'string' ? p['error_type'] : null,
      };
    }
  }
  return { toolCallSeq, toolResult };
}

function describe(found: FoundImport, expected: string): 'already_imported' | 'absent' | 'conflict' {
  if (found.toolCallSeq === null && found.toolResult === null) return 'absent';
  if (found.toolCallSeq === null || found.toolResult === null) return 'conflict';
  if (found.toolResult.errorType !== null || found.toolResult.resultDigest !== expected) return 'conflict';
  return 'already_imported';
}

async function appendImport(config: ChainConfig, record: LoadedRecord, env: NodeJS.ProcessEnv): Promise<void> {
  const { interceptor, writer } = await Interceptor.start(
    {
      checkpointsRoot: config.checkpointsRoot,
      chainId: config.chainId,
      bundleBytes: fs.readFileSync(config.tsaRootsPath),
      pg: {},
      profile: config.profile,
      genesisTs: config.genesisTs,
      pepperId: config.pepperId,
    },
    env,
  );
  try {
    interceptor.register(TOOL_NAME, () => record.incorporation);
    await interceptor.callTool(record.manifest.request_id, TOOL_NAME, record.callId, { manifest_digest: record.digest });
  } finally {
    await writer.close();
  }
}

export async function runImport(args: ImportArgs, env: NodeJS.ProcessEnv, io: CliIo): Promise<number> {
  try {
    const record = loadRecord(args.recordDir);
    const config = ensureChainConfig(args.chainFile, env);

    const found = await findImport({}, config.chainId, record.callId);
    const before = describe(found, record.incorporationDigest);
    if (before === 'conflict') {
      throw new ImportConflictError('an earlier import of this record is incomplete or has a different result; not retrying');
    }
    if (before === 'already_imported') {
      io.out(`already_imported call_id=${record.callId} seq=${String(found.toolResult?.seq)}`);
      return EXIT.OK;
    }

    await appendImport(config, record, env);
    if (env[KILL_HOOK_ENV] === '1') process.kill(process.pid, 'SIGKILL');

    const after = await findImport({}, config.chainId, record.callId);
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
    throw err;
  }
}
