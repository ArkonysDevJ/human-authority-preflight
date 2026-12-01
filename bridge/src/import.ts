// SPDX-License-Identifier: AGPL-3.0-or-later
// Imports the manifest of one record into a TEAR chain through the Interceptor, idempotently.

import type { CliIo, ImportArgs } from './cli.js';

export function runImport(_args: ImportArgs, _env: NodeJS.ProcessEnv, _io: CliIo): Promise<number> {
  return Promise.reject(new Error('not implemented'));
}
