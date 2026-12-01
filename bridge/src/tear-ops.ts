// SPDX-License-Identifier: AGPL-3.0-or-later
// The real TEAR calls behind the TearOps seam. This is the only file that imports TEAR's
// writer, interceptor and namespace modules, so it cannot load on Windows (fs-ext). N2 only.

import * as fs from 'node:fs';
import pg from 'pg';
import { buildEvidencePackage } from 'tamper-evident-agent-recorder/dist/src/chain/evidence.js';
import { LOAD_EVENTS_SQL, checkSqlRow } from 'tamper-evident-agent-recorder/dist/src/chain/sql-rows.js';
import type { SqlEventRow } from 'tamper-evident-agent-recorder/dist/src/chain/sql-rows.js';
import { ChainWriter } from 'tamper-evident-agent-recorder/dist/src/chain/writer.js';
import type { CloseResult } from 'tamper-evident-agent-recorder/dist/src/chain/writer.js';
import { provisionSchema } from 'tamper-evident-agent-recorder/dist/src/db/schema.js';
import { TearError } from 'tamper-evident-agent-recorder/dist/src/errors.js';
import { provisionNamespace } from 'tamper-evident-agent-recorder/dist/src/fs/namespace.js';
import { Interceptor } from 'tamper-evident-agent-recorder/dist/src/interceptor/interceptor.js';
import type { ChainConfig } from './chain-config.js';
import type { FoundImport, LoadedRecord, SealOutcome, TearOps } from './flows.js';

export const TOOL_NAME = 'import_run_manifest';

/** CloseResult reduced to plain, serializable fields. */
export function sealRecord(close: CloseResult): Record<string, unknown> {
  const anchor = close.anchor;
  return {
    result: close.result,
    branch: close.branch,
    ...(anchor === undefined
      ? {}
      : {
          anchor:
            anchor.kind === 'anchored'
              ? { kind: anchor.kind, k: anchor.k, tsa: anchor.tsa, attempts: anchor.attempts.length }
              : { kind: anchor.kind, k: anchor.k, error_type: anchor.errorType, attempts: anchor.attempts.length },
        }),
  };
}

/**
 * The only direct query on TEAR tables (design.md). It uses TEAR's own LOAD_EVENTS_SQL and
 * checkSqlRow, one REPEATABLE READ READ ONLY transaction, and reads event_type, call_id, seq,
 * result_digest and error_type. A missing tear_events table is an error, never an empty chain:
 * the schema is provisioned once when chain.json is created, and never inferred from a missing table.
 */
async function findImport(pgConfig: pg.ClientConfig, chainId: string, callId: string): Promise<FoundImport> {
  const client = new pg.Client(pgConfig);
  await client.connect();
  let rows: SqlEventRow[] = [];
  try {
    await client.query('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY');
    rows = (await client.query<SqlEventRow & Record<string, unknown>>(LOAD_EVENTS_SQL, [chainId])).rows;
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

async function sealChain(config: ChainConfig): Promise<SealOutcome> {
  const writer = await ChainWriter.open({
    checkpointsRoot: config.checkpointsRoot,
    chainId: config.chainId,
    bundleBytes: fs.readFileSync(config.tsaRootsPath),
    pg: {},
    profile: config.profile,
  });
  try {
    const close = await writer.closeChain();
    return { result: close.result, branch: close.branch, record: sealRecord(close) };
  } finally {
    await writer.close();
  }
}

async function buildPackage(config: ChainConfig, outDir: string): Promise<{ rows: number; anchors: number }> {
  const pkg = await buildEvidencePackage({
    checkpointsRoot: config.checkpointsRoot,
    chainId: config.chainId,
    pg: {},
    bundleBytes: fs.readFileSync(config.tsaRootsPath),
    outDir,
  });
  return { rows: pkg.rows, anchors: pkg.copied.length };
}

export const realTearOps: TearOps = {
  provisionSchema,
  provisionNamespace,
  findImport,
  appendImport,
  sealChain,
  buildPackage,
};
