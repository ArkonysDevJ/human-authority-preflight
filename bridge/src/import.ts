// SPDX-License-Identifier: AGPL-3.0-or-later
// Imports the manifest of one record into a TEAR chain through the Interceptor, idempotently.
// The flow is in flows.ts; the real TEAR calls are in tear-ops.ts. Verified by N2 only.

import type { CliIo, ImportArgs } from './cli.js';
import { importFlow } from './flows.js';
import type { TearOps } from './flows.js';
import { realTearOps } from './tear-ops.js';

export function runImport(args: ImportArgs, env: NodeJS.ProcessEnv, io: CliIo, ops: TearOps = realTearOps): Promise<number> {
  return importFlow(args, env, io, ops);
}
