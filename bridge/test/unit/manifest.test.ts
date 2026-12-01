// SPDX-License-Identifier: AGPL-3.0-or-later
// N1. Golden values were computed outside the code under test (PowerShell SHA-256 over the
// manifest strings written below by hand). They are literals on purpose.

import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import {
  buildManifest,
  callIdFor,
  incorporationDigest,
  incorporationObject,
  manifestBytes,
  manifestDigest,
  verifyRecordFiles,
} from '../../src/manifest.js';
import type { RecordFile } from '../../src/manifest.js';

const RID = '3f2b8c1e-5a47-4d9e-9b6a-0c1d2e3f4a5b';
const utf8 = (s: string): Uint8Array => new Uint8Array(Buffer.from(s, 'utf8'));

// Given in a deliberately unsorted order. The empty history is "[]". The last name is "é.json".
function sampleFiles(requestJson = '{"status":"approved"}'): RecordFile[] {
  return [
    { name: '\u00e9.json', content: utf8('{}') },
    { name: 'request.json', content: utf8(requestJson) },
    { name: 'invocation_history.json', content: utf8('[]') },
  ];
}

const GOLDEN_MANIFEST =
  '{"files":[' +
  '{"bytes":2,"name":"invocation_history.json","sha256":"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"},' +
  '{"bytes":21,"name":"request.json","sha256":"c2d6bb123e083756eeb4a59313c74ceae7899a1215bda35de1e2ce06d69e4d50"},' +
  '{"bytes":2,"name":"\u00e9.json","sha256":"44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"}' +
  `],"request_id":"${RID}","schema":"HAP/manifest/v1"}`;
const GOLDEN_DIGEST = '877e41520b3a445963a8f2751c11ebad40f2ff300fea57fae3648048ba906f3f';

test('manifest: canonical bytes match the hand-written golden manifest (non-ASCII name, empty history)', () => {
  const m = buildManifest(RID, sampleFiles());
  assert.equal(Buffer.from(manifestBytes(m)).toString('utf8'), GOLDEN_MANIFEST);
  assert.deepEqual(
    m.files.map((f) => f.name),
    ['invocation_history.json', 'request.json', '\u00e9.json'],
  );
});

test('manifest: digest is SHA-256 over "HAP/manifest/v1" 0x00 canonical bytes (golden)', () => {
  assert.equal(manifestDigest(buildManifest(RID, sampleFiles())), GOLDEN_DIGEST);
});

test('manifest: digest of a manifest with only the empty history (golden)', () => {
  const m = buildManifest(RID, [{ name: 'invocation_history.json', content: utf8('[]') }]);
  assert.equal(manifestDigest(m), '2d4a68bc2e009c8b8e274da866f3cf5adba6ad47ee84c6f902dd28ae0511d230');
});

test('manifest: the digest is domain separated (node:crypto cross-check, not the code under test)', () => {
  const m = buildManifest(RID, sampleFiles());
  const prefixed = createHash('sha256')
    .update(Buffer.concat([Buffer.from('HAP/manifest/v1', 'utf8'), Buffer.from([0]), Buffer.from(GOLDEN_MANIFEST, 'utf8')]))
    .digest('hex');
  const plain = createHash('sha256').update(Buffer.from(GOLDEN_MANIFEST, 'utf8')).digest('hex');
  assert.equal(prefixed, GOLDEN_DIGEST);
  assert.notEqual(plain, GOLDEN_DIGEST);
  assert.equal(manifestDigest(m), prefixed);
});

test('manifest: one changed byte changes the file sha256 and the manifest digest (golden)', () => {
  const a = buildManifest(RID, sampleFiles());
  const b = buildManifest(RID, sampleFiles('{"status":"approvee"}'));
  const fa = a.files.find((f) => f.name === 'request.json');
  const fb = b.files.find((f) => f.name === 'request.json');
  assert.equal(fb?.bytes, fa?.bytes);
  assert.equal(fb?.sha256, '49bcea5524918137ef3ca7d89977e752a93cb1b8da8e750eb50d796108617c88');
  assert.notEqual(fb?.sha256, fa?.sha256);
  assert.equal(manifestDigest(b), '5e65d3b94b742b92e7781a683bb29822d892af1c207a3b4804faff0879ffce4e');
  assert.notEqual(manifestDigest(b), manifestDigest(a));
});

test('manifest: a different request_id changes the digest', () => {
  const other = '00000000-0000-4000-8000-000000000000';
  assert.notEqual(manifestDigest(buildManifest(other, sampleFiles())), GOLDEN_DIGEST);
});

test('callId: deterministic, "hap-import-" + first 32 hex of the digest (golden)', () => {
  const m = buildManifest(RID, sampleFiles());
  assert.equal(callIdFor(manifestDigest(m)), 'hap-import-877e41520b3a445963a8f2751c11ebad');
  assert.equal(callIdFor(manifestDigest(buildManifest(RID, sampleFiles()))), callIdFor(GOLDEN_DIGEST));
});

test('callId: a different record gives a different callId', () => {
  const b = buildManifest(RID, sampleFiles('{"status":"approvee"}'));
  assert.notEqual(callIdFor(manifestDigest(b)), 'hap-import-877e41520b3a445963a8f2751c11ebad');
  assert.equal(callIdFor(manifestDigest(b)), 'hap-import-5e65d3b94b742b92e7781a683bb29822');
});

test('incorporation object and its digest (golden)', () => {
  const obj = incorporationObject(RID, GOLDEN_DIGEST, 3);
  assert.deepEqual(JSON.parse(JSON.stringify(obj)), {
    schema: 'HAP/incorporation/v1',
    request_id: RID,
    manifest_digest: GOLDEN_DIGEST,
    files: 3,
  });
  assert.equal(incorporationDigest(obj), 'd2df975b8c03bd62fcd41d74fe6994b27131ba91f88d75815639195bad424f01');
});

test('verifyRecordFiles: matching files pass', () => {
  const files = new Map(sampleFiles().map((f) => [f.name, f.content]));
  assert.equal(verifyRecordFiles(buildManifest(RID, sampleFiles()), files), null);
});

test('verifyRecordFiles: one changed byte names the file', () => {
  const files = new Map(sampleFiles('{"status":"approvee"}').map((f) => [f.name, f.content]));
  assert.equal(verifyRecordFiles(buildManifest(RID, sampleFiles()), files), 'request.json');
});

test('verifyRecordFiles: a missing file and an unlisted file both fail', () => {
  const manifest = buildManifest(RID, sampleFiles());
  const missing = new Map(sampleFiles().map((f) => [f.name, f.content]));
  missing.delete('request.json');
  assert.equal(verifyRecordFiles(manifest, missing), 'request.json');
  const extra = new Map(sampleFiles().map((f) => [f.name, f.content]));
  extra.set('notes.txt', utf8('x'));
  assert.equal(verifyRecordFiles(manifest, extra), 'notes.txt');
});
