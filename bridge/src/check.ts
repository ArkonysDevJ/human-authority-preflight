// SPDX-License-Identifier: AGPL-3.0-or-later
// Offline check of a record against an evidence package.

import type { CheckArgs, CliIo } from './cli.js';

export function runCheck(_args: CheckArgs, _env: NodeJS.ProcessEnv, _io: CliIo): Promise<number> {
  return Promise.reject(new Error('not implemented'));
}
