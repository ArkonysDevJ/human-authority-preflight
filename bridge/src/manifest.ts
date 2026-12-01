// SPDX-License-Identifier: AGPL-3.0-or-later
// Pure: manifest of one HAP record, its domain-separated digest and the import identifiers.

import { resultDigest, sha256Hex } from 'tamper-evident-agent-recorder/dist/src/crypto/digests.js';
import { canonicalBytes } from 'tamper-evident-agent-recorder/dist/src/json/jcs.js';
import { newJsonObject } from 'tamper-evident-agent-recorder/dist/src/json/strict-json.js';
import type { JsonObject, JsonValue } from 'tamper-evident-agent-recorder/dist/src/json/strict-json.js';

export const MANIFEST_SCHEMA = 'HAP/manifest/v1';
export const INCORPORATION_SCHEMA = 'HAP/incorporation/v1';
export const MANIFEST_FILE_NAME = 'manifest.json';
export const CALL_ID_PREFIX = 'hap-import-';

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

/** Sorted by name in UTF-16 code unit order, the same order JCS uses for object keys. */
function byName(a: { readonly name: string }, b: { readonly name: string }): number {
  return a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
}

export function buildManifest(requestId: string, files: readonly RecordFile[]): Manifest {
  const names = new Set<string>();
  for (const f of files) {
    if (names.has(f.name)) throw new Error('duplicate record file name');
    names.add(f.name);
  }
  const entries: ManifestEntry[] = files
    .map((f) => ({ name: f.name, bytes: f.content.byteLength, sha256: sha256Hex(f.content) }))
    .sort(byName);
  return { schema: MANIFEST_SCHEMA, request_id: requestId, files: entries };
}

export function manifestBytes(manifest: Manifest): Buffer {
  return canonicalBytes(manifest as unknown as JsonValue);
}

/** HEX_LOWER(SHA256(UTF8("HAP/manifest/v1") || 0x00 || canonical manifest bytes)). */
export function manifestDigest(manifest: Manifest): string {
  const prefix = Buffer.concat([Buffer.from(MANIFEST_SCHEMA, 'utf8'), Buffer.from([0x00])]);
  return sha256Hex(Buffer.concat([prefix, manifestBytes(manifest)]));
}

export function callIdFor(digest: string): string {
  return CALL_ID_PREFIX + digest.slice(0, 32);
}

export function incorporationObject(requestId: string, digest: string, fileCount: number): JsonObject {
  const o = newJsonObject();
  o['schema'] = INCORPORATION_SCHEMA;
  o['request_id'] = requestId;
  o['manifest_digest'] = digest;
  o['files'] = fileCount;
  return o;
}

/** The value TEAR records as result_digest of the tool_result. Anyone can recompute it without the pepper. */
export function incorporationDigest(incorporation: JsonObject): string {
  return resultDigest(incorporation);
}

/** Returns the name of the first record file that does not match the manifest, or null. */
export function verifyRecordFiles(manifest: Manifest, files: ReadonlyMap<string, Uint8Array>): string | null {
  for (const entry of manifest.files) {
    const content = files.get(entry.name);
    if (content === undefined) return entry.name;
    if (content.byteLength !== entry.bytes || sha256Hex(content) !== entry.sha256) return entry.name;
  }
  const listed = new Set(manifest.files.map((f) => f.name));
  for (const name of [...files.keys()].sort()) {
    if (!listed.has(name)) return name;
  }
  return null;
}
