import { createPublicKey, verify } from 'node:crypto';

const MAX_ASSET_BYTES = 2 * 1024 * 1024 * 1024;
const RELEASE_HOSTS = new Set(['github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com']);
const PLATFORM_KEYS = new Set(['darwin-arm64', 'darwin-x64', 'win32-x64']);

export interface CliReleaseAsset { readonly name: string; readonly url: string; readonly size: number; readonly sha256: string; }
export interface SignedCliManifest { readonly schema: 1; readonly tag: string; readonly version: string; readonly minAppVersion: string; readonly assets: Readonly<Record<string, CliReleaseAsset>>; }

/** Verifies raw bytes before parsing a manifest or trusting any of its fields. */
export function verifyAndParseCliManifest(raw: Uint8Array, signature: Uint8Array, publicKeyPem: string | undefined): SignedCliManifest {
  if (publicKeyPem === undefined || publicKeyPem.trim() === '') throw new Error('update_public_key_missing');
  let key: ReturnType<typeof createPublicKey>;
  try { key = createPublicKey(publicKeyPem); } catch { throw new Error('update_public_key_invalid'); }
  if (key.asymmetricKeyType !== 'ed25519') throw new Error('update_public_key_type_invalid');
  if (!verify(null, raw, key, signature)) throw new Error('update_manifest_signature_invalid');
  let value: unknown;
  try { value = JSON.parse(new TextDecoder().decode(raw)); } catch { throw new Error('update_manifest_json_invalid'); }
  return parseManifest(value);
}

function parseManifest(value: unknown): SignedCliManifest {
  if (!record(value) || value['schema'] !== 1 || !record(value['assets'])) throw new Error('update_manifest_shape_invalid');
  const tag = tagValue(value['tag']); const version = semverValue(value['version']);
  if (tag !== `v${version}`) throw new Error('update_manifest_tag_mismatch');
  const assets: Record<string, CliReleaseAsset> = {};
  for (const [platform, asset] of Object.entries(value['assets'])) {
    if (!PLATFORM_KEYS.has(platform)) throw new Error('update_manifest_platform_invalid');
    assets[platform] = parseAsset(asset);
  }
  if (Object.keys(assets).length === 0) throw new Error('update_manifest_assets_empty');
  return { schema: 1, tag, version, minAppVersion: semverValue(value['min_app_version']), assets };
}

function parseAsset(value: unknown): CliReleaseAsset {
  if (!record(value) || typeof value['name'] !== 'string' || !/^[A-Za-z0-9._-]+$/.test(value['name'])) throw new Error('update_manifest_asset_name_invalid');
  if (typeof value['size'] !== 'number' || !Number.isSafeInteger(value['size']) || value['size'] <= 0 || value['size'] > MAX_ASSET_BYTES) throw new Error('update_manifest_asset_size_invalid');
  if (typeof value['sha256'] !== 'string' || !/^[a-f0-9]{64}$/i.test(value['sha256'])) throw new Error('update_manifest_asset_digest_invalid');
  if (typeof value['url'] !== 'string' || !trustedReleaseUrl(value['url'])) throw new Error('update_manifest_asset_url_invalid');
  return { name: value['name'], url: value['url'], size: value['size'], sha256: value['sha256'].toLowerCase() };
}

export function trustedReleaseUrl(value: string): boolean {
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:' || !RELEASE_HOSTS.has(url.hostname) || url.username || url.password) return false;
    return url.hostname !== 'github.com' || /^\/Dev-Toolbelt\/dev-team-agents\/releases\/download\/v\d+\.\d+\.\d+\//.test(url.pathname);
  } catch { return false; }
}

export function compareSemver(left: string, right: string): number {
  const a = parts(left); const b = parts(right);
  if (a === null || b === null) throw new Error('update_semver_invalid');
  for (const i of [0, 1, 2] as const) if (a.numbers[i] !== b.numbers[i]) return a.numbers[i] - b.numbers[i];
  if (a.pre === null) return b.pre === null ? 0 : 1;
  if (b.pre === null) return -1;
  for (let i = 0; i < Math.max(a.pre.length, b.pre.length); i += 1) { const x = a.pre[i]; const y = b.pre[i]; if (x === undefined) return -1; if (y === undefined) return 1; if (x === y) continue; const xn = /^\d+$/.test(x); const yn = /^\d+$/.test(y); if (xn && yn) return Number(x) - Number(y); if (xn) return -1; if (yn) return 1; return x < y ? -1 : 1; }
  return 0;
}

function semverValue(value: unknown): string { if (typeof value !== 'string' || parts(value) === null) throw new Error('update_manifest_version_invalid'); return value; }
function tagValue(value: unknown): string { if (typeof value !== 'string' || !value.startsWith('v') || parts(value.slice(1)) === null) throw new Error('update_manifest_tag_invalid'); return value; }
function parts(value: string): { readonly numbers: readonly [number, number, number]; readonly pre: readonly string[] | null } | null { const match = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$/.exec(value); return match === null ? null : { numbers: [Number(match[1]), Number(match[2]), Number(match[3])], pre: match[4]?.split('.') ?? null }; }
function record(value: unknown): value is Record<string, unknown> { return value !== null && typeof value === 'object' && !Array.isArray(value); }
