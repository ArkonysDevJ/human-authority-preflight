// SPDX-License-Identifier: AGPL-3.0-or-later
// Closes the chain and builds the evidence package. It never provisions.
// The flow is in flows.ts; the real TEAR calls are in tear-ops.ts. Verified by N2 only.

import type { CliIo, SealArgs } from './cli.js';
import { sealFlow } from './flows.js';
import type { TearOps } from './flows.js';
import { realTearOps } from './tear-ops.js';

export function runSeal(args: SealArgs, env: NodeJS.ProcessEnv, io: CliIo, ops: TearOps = realTearOps): Promise<number> {
  return sealFlow(args, env, io, ops);
}
