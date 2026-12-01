// SPDX-License-Identifier: AGPL-3.0-or-later
// Command line of the bridge: export, import, seal, check.

export const EXIT = { OK: 0, CHECK_FAILED: 1, BAD_INPUT: 2, INTERNAL: 3 } as const;

export interface CliIo {
  out(line: string): void;
  err(line: string): void;
}

export interface ExportArgs {
  readonly requestId: string;
  readonly hapCommit: string;
  readonly outDir: string;
}
export interface ImportArgs {
  readonly recordDir: string;
  readonly chainFile: string;
}
export interface SealArgs {
  readonly chainFile: string;
  readonly outDir: string;
}
export interface CheckArgs {
  readonly recordDir: string;
  readonly packageDir: string;
}

/** Each command returns its exit code. The default implementations load their modules on demand. */
export interface CliDeps {
  exportRecord?: (args: ExportArgs, env: NodeJS.ProcessEnv, io: CliIo) => Promise<number>;
  importRecord?: (args: ImportArgs, env: NodeJS.ProcessEnv, io: CliIo) => Promise<number>;
  sealChain?: (args: SealArgs, env: NodeJS.ProcessEnv, io: CliIo) => Promise<number>;
  checkPackage?: (args: CheckArgs, env: NodeJS.ProcessEnv, io: CliIo) => Promise<number>;
}

export function run(_argv: readonly string[], _env: NodeJS.ProcessEnv, _io: CliIo, _deps?: CliDeps): Promise<number> {
  return Promise.reject(new Error('not implemented'));
}
