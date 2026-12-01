// SPDX-License-Identifier: AGPL-3.0-or-later
// Pure: manifest of one HAP record, its domain-separated digest and the import identifiers.

import type { JsonObject } from 'tamper-evident-agent-recorder/dist/src/json/strict-json.js';

export const MANIFEST_SCHEMA = 'HAP/manifest/v1';
export const INCORPORATION_SCHEMA = 'HAP/incorporation/v1';
export const MANIFEST_FILE_NAME = 'manifest.json';

export interface RecordFile {
  readonly name: string;
  readonly content: Uint8Array;
}

export interface ManifestEntry {
  readonly name: string;
  readonly bytes: number;
  readonly sha256: string;
}

export interface Manifest {
  readonly schema: typeof MANIFEST_SCHEMA;
  readonly request_id: string;
  readonly files: readonly ManifestEntry[];
}

const NOT_IMPLEMENTED = 'not implemented';

export function buildManifest(_requestId: string, _files: readonly RecordFile[]): Manifest {
  throw new Error(NOT_IMPLEMENTED);
}

export function manifestBytes(_manifest: Manifest): Buffer {
  throw new Error(NOT_IMPLEMENTED);
}

export function manifestDigest(_manifest: Manifest): string {
  throw new Error(NOT_IMPLEMENTED);
}

export function callIdFor(_digest: string): string {
  throw new Error(NOT_IMPLEMENTED);
}

export function incorporationObject(_requestId: string, _digest: string, _fileCount: number): JsonObject {
  throw new Error(NOT_IMPLEMENTED);
}

export function incorporationDigest(_incorporation: JsonObject): string {
  throw new Error(NOT_IMPLEMENTED);
}

/** Returns the name of the first record file that does not match the manifest, or null. */
export function verifyRecordFiles(_manifest: Manifest, _files: ReadonlyMap<string, Uint8Array>): string | null {
  throw new Error(NOT_IMPLEMENTED);
}
