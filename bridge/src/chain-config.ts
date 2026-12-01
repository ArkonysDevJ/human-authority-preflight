// SPDX-License-Identifier: AGPL-3.0-or-later
// chain.json: the public parameters of one demo chain. It never holds the pepper.
// genesisTs is fixed when the file is first written, so a restart cannot cause
// CHAIN_INITIALIZATION_CONFLICT.

import { randomUUID } from 'node:crypto';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ConfigError } from './read-run.js';

export interface ChainConfig {
  readonly chainId: string;
  readonly genesisTs: string;
  readonly pepperId: string;
  readonly profile: 'base';
  readonly checkpointsRoot: string;
  readonly tsaRootsPath: string;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const TS_RE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$/;

/** certs/tsa_roots.pem of the TEAR clone at the repository root (.tear/). */
export function defaultTsaRootsPath(): string {
  return fileURLToPath(new URL('../../../.tear/certs/tsa_roots.pem', import.meta.url));
}

function isString(v: unknown): v is string {
  return typeof v === 'string' && v !== '';
}

export function loadChainConfig(file: string): ChainConfig {
  let parsed: unknown;
  try {
    parsed = JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    throw new ConfigError('chain file is missing or is not valid JSON');
  }
  const o = parsed as Record<string, unknown> | null;
  if (
    o === null ||
    typeof o !== 'object' ||
    !isString(o['chainId']) ||
    !UUID_RE.test(o['chainId']) ||
    !isString(o['genesisTs']) ||
    !TS_RE.test(o['genesisTs']) ||
    !isString(o['pepperId']) ||
    o['profile'] !== 'base' ||
    !isString(o['checkpointsRoot']) ||
    !isString(o['tsaRootsPath'])
  ) {
    throw new ConfigError('chain file does not have the expected fields');
  }
  return {
    chainId: o['chainId'],
    genesisTs: o['genesisTs'],
    pepperId: o['pepperId'],
    profile: 'base',
    checkpointsRoot: o['checkpointsRoot'],
    tsaRootsPath: o['tsaRootsPath'],
  };
}

/**
 * Loads chain.json, or creates it once from the environment (created = true):
 * BRIDGE_PEPPER_ID and BRIDGE_CHECKPOINTS_ROOT (required), BRIDGE_CHAIN_ID and BRIDGE_TSA_ROOTS (optional).
 * An existing file is never overwritten.
 */
export function ensureChainConfig(file: string, env: NodeJS.ProcessEnv, now: () => Date = () => new Date()): { config: ChainConfig; created: boolean } {
  if (fs.existsSync(file)) return { config: loadChainConfig(file), created: false };
  const pepperId = env['BRIDGE_PEPPER_ID'];
  const root = env['BRIDGE_CHECKPOINTS_ROOT'];
  if (!isString(pepperId)) throw new ConfigError('BRIDGE_PEPPER_ID is required to create the chain file');
  if (!isString(root)) throw new ConfigError('BRIDGE_CHECKPOINTS_ROOT is required to create the chain file');
  const chainId = env['BRIDGE_CHAIN_ID'] ?? randomUUID();
  if (!UUID_RE.test(chainId)) throw new ConfigError('BRIDGE_CHAIN_ID must be a lowercase UUID');
  const tsa = env['BRIDGE_TSA_ROOTS'];
  const config: ChainConfig = {
    chainId,
    genesisTs: now().toISOString(),
    pepperId,
    profile: 'base',
    checkpointsRoot: path.resolve(root),
    tsaRootsPath: path.resolve(isString(tsa) ? tsa : defaultTsaRootsPath()),
  };
  fs.mkdirSync(path.dirname(path.resolve(file)), { recursive: true });
  fs.writeFileSync(file, `${JSON.stringify(config, null, 2)}\n`, { flag: 'wx' });
  return { config, created: true };
}
