// SPDX-License-Identifier: AGPL-3.0-or-later
// Reads one HAP request with the two read-only roles and writes the record (expediente).
//
// Known limit, declared: hap.approvals is not readable by hap_agent or hap_observer, so the record
// has the request status but not the approval row. No grant is added.

import * as fs from 'node:fs';
import * as path from 'node:path';
import pg from 'pg';
import { canonicalBytes } from 'tamper-evident-agent-recorder/dist/src/json/jcs.js';
import type { JsonValue } from 'tamper-evident-agent-recorder/dist/src/json/strict-json.js';
import { MANIFEST_FILE_NAME, buildManifest, manifestBytes } from './manifest.js';
import type { Manifest, RecordFile } from './manifest.js';

export const AGENT_ROLE = 'hap_agent';
export const OBSERVER_ROLE = 'hap_observer';

/** The configured HAP user is not one of the two allowed read-only roles. */
export class RoleRefusedError extends Error {}
/** A read failed. The message names the stage only, never driver text. */
export class ReadRunError extends Error {}
export class RequestNotFoundError extends Error {}
/** A required setting is missing or invalid. */
export class ConfigError extends Error {}

export interface QueryResult {
  readonly rows: Record<string, unknown>[];
}

export interface SqlClient {
  connect(): Promise<void>;
  query(text: string, values?: unknown[]): Promise<QueryResult>;
  end(): Promise<void>;
}

export interface ClientParams {
  readonly host: string;
  readonly port: number;
  readonly database: string;
  readonly user: string;
  readonly password: string;
}

export type ClientFactory = (params: ClientParams) => SqlClient;

export interface HapSettings {
  readonly host: string;
  readonly port: number;
  readonly database: string;
  readonly secretDir: string;
}

export interface RoleConfig {
  readonly agent: string;
  readonly observer: string;
}

export interface ReadRunOptions {
  readonly requestId: string;
  readonly hapCommit: string;
  readonly settings: HapSettings;
  readonly roles: RoleConfig;
  readonly factory: ClientFactory;
  readonly readPassword?: (secretDir: string, role: string) => string;
}

export interface RunRecord {
  readonly requestId: string;
  readonly files: readonly RecordFile[];
}

/** Timestamps are formatted by PostgreSQL in UTC ISO-8601 text. JavaScript never reformats them. */
const TS_FORMAT = `'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'`;
const ts = (column: string): string => `to_char(${column} AT TIME ZONE 'UTC', ${TS_FORMAT}) AS ${column}`;

const SQL_BEGIN = 'BEGIN';
const SQL_MODE = 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY';
const SQL_COMMIT = 'COMMIT';
const SQL_NOW = `SELECT to_char(now() AT TIME ZONE 'UTC', ${TS_FORMAT}) AS exported_at`;
const SQL_REQUEST =
  `SELECT request_id::text AS request_id, operation, params, target, status, ${ts('created_at')}, ${ts('expires_at')}, ` +
  `result, outcome, ${ts('updated_at')} FROM hap.requests WHERE request_id = $1::uuid`;
const SQL_HISTORY =
  `SELECT history_id::text AS history_id, request_id::text AS request_id, operation, ${ts('invoked_at')}, outcome, client_info ` +
  'FROM hap.invocation_history WHERE request_id = $1::uuid ORDER BY history_id ASC';
const SQL_RESOURCE =
  `SELECT counter_name, counter_value::text AS counter_value, ${ts('updated_at')} FROM hap.resource ORDER BY counter_name ASC`;

function required(env: NodeJS.ProcessEnv, name: string): string {
  const v = env[name];
  if (v === undefined || v === '') throw new ConfigError(`${name} is required`);
  return v;
}

/** Same variable names as hap/config.py. */
export function settingsFromEnv(env: NodeJS.ProcessEnv): HapSettings {
  const portText = required(env, 'HAP_DB_PORT');
  if (!/^[0-9]{1,5}$/.test(portText)) throw new ConfigError('HAP_DB_PORT must be an integer');
  return {
    host: required(env, 'HAP_DB_HOST'),
    port: Number(portText),
    database: required(env, 'HAP_DB_NAME'),
    secretDir: required(env, 'HAP_SECRET_DIR'),
  };
}

/** The roles can be configured only so that a wrong one can be refused (TB1-R7). */
export function rolesFromEnv(env: NodeJS.ProcessEnv): RoleConfig {
  const agent = env['HAP_BRIDGE_AGENT_ROLE'];
  const observer = env['HAP_BRIDGE_OBSERVER_ROLE'];
  return {
    agent: agent === undefined || agent === '' ? AGENT_ROLE : agent,
    observer: observer === undefined || observer === '' ? OBSERVER_ROLE : observer,
  };
}

export function assertRoles(roles: RoleConfig): void {
  if (roles.agent !== AGENT_ROLE || roles.observer !== OBSERVER_ROLE) {
    throw new RoleRefusedError(`the configured HAP role is not allowed; only ${AGENT_ROLE} and ${OBSERVER_ROLE} are used`);
  }
}

/** Mirrors hap/config.py load_password: one trailing newline removed, nothing else altered. */
export function readPassword(secretDir: string, role: string): string {
  if (role === '' || role === '.' || role === '..' || /[/\\\0]/.test(role)) throw new ConfigError('Invalid role name for secret file');
  let raw: Buffer;
  try {
    raw = fs.readFileSync(path.join(secretDir, role));
  } catch {
    throw new ConfigError(`Secret file for role '${role}' not found or unreadable`);
  }
  let text: string;
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(raw);
  } catch {
    throw new ConfigError(`Secret file for role '${role}' is not valid UTF-8`);
  }
  if (text.endsWith('\r\n')) text = text.slice(0, -2);
  else if (text.endsWith('\n')) text = text.slice(0, -1);
  if (text === '') throw new ConfigError(`Secret file for role '${role}' is empty`);
  return text;
}

/** Default factory: a pg client. Rows are returned untouched. */
export const pgClientFactory: ClientFactory = (p) => {
  const client = new pg.Client({ host: p.host, port: p.port, database: p.database, user: p.user, password: p.password });
  return {
    connect: async () => {
      await client.connect();
    },
    query: async (text, values) => {
      const r = await client.query<Record<string, unknown>>(text, values);
      return { rows: r.rows };
    },
    end: async () => {
      await client.end();
    },
  };
};

type Stage = 'connect' | 'export_time' | 'request' | 'history' | 'resource';

/** One read-only REPEATABLE READ transaction as one role. The client is always ended. */
async function inReadOnlyTransaction<T>(
  opts: ReadRunOptions,
  role: string,
  work: (q: (stage: Stage, text: string, values?: unknown[]) => Promise<Record<string, unknown>[]>) => Promise<T>,
): Promise<T> {
  const password = (opts.readPassword ?? readPassword)(opts.settings.secretDir, role);
  const client = opts.factory({ host: opts.settings.host, port: opts.settings.port, database: opts.settings.database, user: role, password });
  const fail = (stage: Stage): ReadRunError => new ReadRunError(`HAP read failed at stage ${stage}`);
  try {
    try {
      await client.connect();
      await client.query(SQL_BEGIN);
      await client.query(SQL_MODE);
    } catch {
      throw fail('connect');
    }
    const result = await work(async (stage, text, values) => {
      try {
        return (await client.query(text, values)).rows;
      } catch {
        throw fail(stage);
      }
    });
    try {
      await client.query(SQL_COMMIT);
    } catch {
      throw fail('connect');
    }
    return result;
  } finally {
    try {
      await client.end();
    } catch {
      // The connection is already unusable; nothing to add and nothing to leak.
    }
  }
}

function file(name: string, value: unknown): RecordFile {
  return { name, content: new Uint8Array(canonicalBytes(value as JsonValue)) };
}

export async function readRun(opts: ReadRunOptions): Promise<RunRecord> {
  assertRoles(opts.roles);

  const agent = await inReadOnlyTransaction(opts, opts.roles.agent, async (q) => {
    const now = await q('export_time', SQL_NOW);
    const exportedAt = now[0]?.['exported_at'];
    if (typeof exportedAt !== 'string') throw new ReadRunError('HAP read failed at stage export_time');
    const request = await q('request', SQL_REQUEST, [opts.requestId]);
    if (request.length !== 1) throw new RequestNotFoundError('request not found');
    const history = await q('history', SQL_HISTORY, [opts.requestId]);
    return { exportedAt, request: request[0], history };
  });

  const resource = await inReadOnlyTransaction(opts, opts.roles.observer, (q) => q('resource', SQL_RESOURCE));

  const meta = {
    request_id: opts.requestId,
    exported_at: agent.exportedAt,
    hap_roles: [opts.roles.agent, opts.roles.observer],
    hap_commit: opts.hapCommit,
  };
  return {
    requestId: opts.requestId,
    files: [
      file('request.json', agent.request),
      file('invocation_history.json', agent.history),
      file('resource_snapshot.json', resource),
      file('export_meta.json', meta),
    ],
  };
}

/** Writes the record files and manifest.json. The directory must be missing or empty. */
export function writeRecord(record: RunRecord, outDir: string): Manifest {
  if (fs.existsSync(outDir)) {
    if (!fs.statSync(outDir).isDirectory() || fs.readdirSync(outDir).length > 0) throw new ConfigError('output directory is not empty');
  } else {
    fs.mkdirSync(outDir, { recursive: true });
  }
  const manifest = buildManifest(record.requestId, record.files);
  for (const f of record.files) fs.writeFileSync(path.join(outDir, f.name), f.content, { flag: 'wx' });
  fs.writeFileSync(path.join(outDir, MANIFEST_FILE_NAME), manifestBytes(manifest), { flag: 'wx' });
  return manifest;
}
