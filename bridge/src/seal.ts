// SPDX-License-Identifier: AGPL-3.0-or-later
// Closes the chain and builds the evidence package. Verified by N2 only.

import * as fs from 'node:fs';
import * as path from 'node:path';
import { buildEvidencePackage } from 'tamper-evident-agent-recorder/dist/src/chain/evidence.js';
import { ChainWriter } from 'tamper-evident-agent-recorder/dist/src/chain/writer.js';
import type { CloseResult } from 'tamper-evident-agent-recorder/dist/src/chain/writer.js';
import { TearError } from 'tamper-evident-agent-recorder/dist/src/errors.js';
import { loadChainConfig } from './chain-config.js';
import { EXIT } from './cli.js';
import type { CliIo, SealArgs } from './cli.js';

export const SEAL_FILE_NAME = 'seal.json';
export const PACKAGE_TSA_ROOTS_NAME = 'tsa_roots.pem';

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

export async function runSeal(args: SealArgs, _env: NodeJS.ProcessEnv, io: CliIo): Promise<number> {
  const config = loadChainConfig(args.chainFile);
  const bundleBytes = fs.readFileSync(config.tsaRootsPath);
  const pgConfig = {};
  try {
    const writer = await ChainWriter.open({
      checkpointsRoot: config.checkpointsRoot,
      chainId: config.chainId,
      bundleBytes,
      pg: pgConfig,
      profile: config.profile,
    });
    let close: CloseResult;
    try {
      close = await writer.closeChain();
    } finally {
      await writer.close();
    }
    const seal = `${JSON.stringify(sealRecord(close), null, 2)}\n`;
    fs.writeFileSync(path.join(path.dirname(path.resolve(args.chainFile)), SEAL_FILE_NAME), seal);

    const pkg = await buildEvidencePackage({
      checkpointsRoot: config.checkpointsRoot,
      chainId: config.chainId,
      pg: pgConfig,
      bundleBytes,
      outDir: args.outDir,
    });
    // Public files, so that check needs nothing but the package.
    fs.writeFileSync(path.join(args.outDir, SEAL_FILE_NAME), seal);
    fs.writeFileSync(path.join(args.outDir, PACKAGE_TSA_ROOTS_NAME), bundleBytes);
    io.out(`sealed result=${close.result} branch=${close.branch} rows=${String(pkg.rows)} anchors=${String(pkg.copied.length)} package=${args.outDir}`);
    return EXIT.OK;
  } catch (err) {
    if (err instanceof TearError) {
      io.err(`error: TEAR refused the operation (${err.code})`);
      return EXIT.INTERNAL;
    }
    throw err;
  }
}
