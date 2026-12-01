// SPDX-License-Identifier: AGPL-3.0-or-later
// Closes the chain and builds the evidence package.

import type { CliIo, SealArgs } from './cli.js';

export function runSeal(_args: SealArgs, _env: NodeJS.ProcessEnv, _io: CliIo): Promise<number> {
  return Promise.reject(new Error('not implemented'));
}
