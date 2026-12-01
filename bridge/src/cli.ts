// SPDX-License-Identifier: AGPL-3.0-or-later
// Command line of the bridge: export, import, seal, check.
//
// Argument handling is strict and never echoes what the user typed, so a secret passed by mistake
// does not reach stdout or stderr. The modules that load TEAR's writer (and so fs-ext) are loaded
// on demand, which keeps this file importable in N1.

import * as fs from 'node:fs';
import { pathToFileURL } from 'node:url';
import { manifestDigest } from './manifest.js';
import {
  ConfigError,
  ReadRunError,
  RequestNotFoundError,
  RoleRefusedError,
  assertRoles,
  pgClientFactory,
  readRun,
  rolesFromEnv,
  settingsFromEnv,
  writeRecord,
} from './read-run.js';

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

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const COMMIT_RE = /^[0-9a-f]{40}$/;

const FLAGS = {
  export: ['--request', '--hap-commit', '--out'],
  import: ['--record', '--chain'],
  seal: ['--chain', '--out'],
  check: ['--record', '--package'],
} as const;

type Command = keyof typeof FLAGS;

class UsageError extends Error {}

function isCommand(name: string | undefined): name is Command {
  return name !== undefined && Object.prototype.hasOwnProperty.call(FLAGS, name);
}

/** Parses `--flag value` and `--flag=value`. Every flag of the command must appear exactly once. */
function parseFlags(command: Command, rest: readonly string[]): Map<string, string> {
  const allowed: readonly string[] = FLAGS[command];
  const found = new Map<string, string>();
  for (let i = 0; i < rest.length; i += 1) {
    const token = rest[i] as string;
    const eq = token.indexOf('=');
    const flag = token.startsWith('--') && eq > 0 ? token.slice(0, eq) : token;
    if (/pepper/i.test(flag)) {
      throw new UsageError('the pepper is read from the environment only (TEAR_HMAC_PEPPER) and is never accepted as an argument');
    }
    if (!allowed.includes(flag)) throw new UsageError('unknown or unexpected option');
    if (found.has(flag)) throw new UsageError('repeated option');
    let value: string | undefined;
    if (eq > 0 && token.startsWith('--')) value = token.slice(eq + 1);
    else {
      i += 1;
      value = rest[i];
    }
    if (value === undefined || value === '') throw new UsageError('an option has no value');
    found.set(flag, value);
  }
  for (const flag of allowed) if (!found.has(flag)) throw new UsageError('a required option is missing');
  return found;
}

function isEmptyOrMissingDir(dir: string): boolean {
  if (!fs.existsSync(dir)) return true;
  return fs.statSync(dir).isDirectory() && fs.readdirSync(dir).length === 0;
}

const USAGE = [
  'usage:',
  '  export --request <uuid> --hap-commit <sha> --out <dir>',
  '  import --record <dir> --chain <chain.json>',
  '  seal   --chain <chain.json> --out <package-dir>',
  '  check  --record <dir> --package <package-dir>',
].join('\n');

async function defaultExport(args: ExportArgs, env: NodeJS.ProcessEnv, io: CliIo): Promise<number> {
  // Role refusal comes first: before any other setting, any secret file and any connection.
  const roles = rolesFromEnv(env);
  assertRoles(roles);
  const settings = settingsFromEnv(env);
  const record = await readRun({ requestId: args.requestId, hapCommit: args.hapCommit, settings, roles, factory: pgClientFactory });
  const manifest = writeRecord(record, args.outDir);
  io.out(`exported request=${args.requestId} files=${String(manifest.files.length)} manifest_digest=${manifestDigest(manifest)}`);
  return EXIT.OK;
}

async function defaultImport(args: ImportArgs, env: NodeJS.ProcessEnv, io: CliIo): Promise<number> {
  return (await import('./import.js')).runImport(args, env, io);
}

async function defaultSeal(args: SealArgs, env: NodeJS.ProcessEnv, io: CliIo): Promise<number> {
  return (await import('./seal.js')).runSeal(args, env, io);
}

async function defaultCheck(args: CheckArgs, env: NodeJS.ProcessEnv, io: CliIo): Promise<number> {
  return (await import('./check.js')).runCheck(args, env, io);
}

export async function run(argv: readonly string[], env: NodeJS.ProcessEnv, io: CliIo, deps: CliDeps = {}): Promise<number> {
  const [command, ...rest] = argv;
  try {
    if (!isCommand(command)) throw new UsageError('unknown command');
    const f = parseFlags(command, rest);
    const get = (flag: string): string => f.get(flag) as string;

    switch (command) {
      case 'export': {
        const requestId = get('--request');
        if (!UUID_RE.test(requestId)) throw new UsageError('--request must be a lowercase UUID');
        const hapCommit = get('--hap-commit');
        if (!COMMIT_RE.test(hapCommit)) throw new UsageError('--hap-commit must be 40 lowercase hex characters');
        const outDir = get('--out');
        if (!isEmptyOrMissingDir(outDir)) throw new UsageError('--out must be a missing or empty directory');
        return await (deps.exportRecord ?? defaultExport)({ requestId, hapCommit, outDir }, env, io);
      }
      case 'import':
        return await (deps.importRecord ?? defaultImport)({ recordDir: get('--record'), chainFile: get('--chain') }, env, io);
      case 'seal': {
        const outDir = get('--out');
        if (fs.existsSync(outDir)) throw new UsageError('--out must not exist yet');
        return await (deps.sealChain ?? defaultSeal)({ chainFile: get('--chain'), outDir }, env, io);
      }
      case 'check':
        return await (deps.checkPackage ?? defaultCheck)({ recordDir: get('--record'), packageDir: get('--package') }, env, io);
    }
  } catch (err) {
    if (err instanceof UsageError) {
      io.err(`error: ${err.message}`);
      io.err(USAGE);
      return EXIT.BAD_INPUT;
    }
    // Only messages written in this package are shown. Anything else is reduced to its class name.
    if (err instanceof RoleRefusedError || err instanceof ConfigError || err instanceof RequestNotFoundError) {
      io.err(`error: ${err.message}`);
      return EXIT.BAD_INPUT;
    }
    if (err instanceof ReadRunError) {
      io.err(`error: ${err.message}`);
      return EXIT.INTERNAL;
    }
    io.err(`internal error (${err instanceof Error ? err.name : 'unknown'})`);
    return EXIT.INTERNAL;
  }
}

const entry = process.argv[1];
if (entry !== undefined && import.meta.url === pathToFileURL(entry).href) {
  const io: CliIo = {
    out: (line) => process.stdout.write(`${line}\n`),
    err: (line) => process.stderr.write(`${line}\n`),
  };
  run(process.argv.slice(2), process.env, io).then(
    (code) => {
      process.exitCode = code;
    },
    () => {
      io.err('internal error');
      process.exitCode = EXIT.INTERNAL;
    },
  );
}
