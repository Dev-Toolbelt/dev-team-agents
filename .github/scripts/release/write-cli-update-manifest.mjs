import { createPrivateKey, sign } from 'node:crypto';
import { readFile, stat, writeFile } from 'node:fs/promises';
import { basename, resolve } from 'node:path';

const usage = 'usage: write-cli-update-manifest.mjs --tag vX.Y.Z --min-app X.Y.Z --private-key <path> --out <dir> --asset <platform>=<path>=<url> [...]';
const args = process.argv.slice(2);
const value = (name) => {
  const index = args.indexOf(name);
  if (index < 0 || args[index + 1] === undefined) throw new Error(`${usage}\nmissing ${name}`);
  return args[index + 1];
};

try {
  const tag = value('--tag');
  const minAppVersion = value('--min-app');
  const out = resolve(value('--out'));
  if (!/^v\d+\.\d+\.\d+$/.test(tag) || !/^\d+\.\d+\.\d+$/.test(minAppVersion)) throw new Error('invalid release version');
  const assets = {};
  for (let index = 0; index < args.length; index += 1) {
    if (args[index] !== '--asset') continue;
    const [platform, path, url] = (args[index + 1] ?? '').split('=', 3);
    if (!/^(darwin-arm64|darwin-x64|win32-x64)$/.test(platform) || path === undefined || url === undefined) throw new Error('invalid --asset');
    const bytes = await readFile(resolve(path));
    const info = await stat(resolve(path));
    if (!info.isFile() || bytes.length === 0) throw new Error(`asset is not a non-empty file: ${path}`);
    assets[platform] = { name: basename(path), url, size: bytes.length, sha256: (await import('node:crypto')).createHash('sha256').update(bytes).digest('hex') };
  }
  if (Object.keys(assets).length === 0) throw new Error('at least one verified asset is required');
  const key = createPrivateKey(await readFile(resolve(value('--private-key'))));
  if (key.asymmetricKeyType !== 'ed25519') throw new Error('CLI update signing key must be Ed25519');
  const manifest = Buffer.from(`${JSON.stringify({ schema: 1, tag, version: tag.slice(1), min_app_version: minAppVersion, assets })}\n`, 'utf8');
  await writeFile(resolve(out, 'devteam-cli-update-v1.json'), manifest, { mode: 0o644 });
  await writeFile(resolve(out, 'devteam-cli-update-v1.json.sig'), sign(null, manifest, key), { mode: 0o644 });
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 2;
}
