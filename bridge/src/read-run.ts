// SPDX-License-Identifier: AGPL-3.0-or-later
// Reads one HAP request with the two read-only roles and writes the record (expediente).

import type { Manifest, RecordFile } from './manifest.js';

export const AGENT_ROLE = 'hap_agent';
export const OBSERVER_ROLE = 'hap_observer';

export class RoleRefusedError extends Error {}
export class ReadRunError extends Error {}
export class RequestNotFoundError extends Error {}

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

const NOT_IMPLEMENTED = 'not implemented';

export function settingsFromEnv(_env: NodeJS.ProcessEnv): HapSettings {
  throw new Error(NOT_IMPLEMENTED);
}

export function rolesFromEnv(_env: NodeJS.ProcessEnv): RoleConfig {
  throw new Error(NOT_IMPLEMENTED);
}

export function assertRoles(_roles: RoleConfig): void {
  throw new Error(NOT_IMPLEMENTED);
}

export function readPassword(_secretDir: string, _role: string): string {
  throw new Error(NOT_IMPLEMENTED);
}

export function readRun(_opts: ReadRunOptions): Promise<RunRecord> {
  return Promise.reject(new Error(NOT_IMPLEMENTED));
}

export function writeRecord(_record: RunRecord, _outDir: string): Manifest {
  throw new Error(NOT_IMPLEMENTED);
}
