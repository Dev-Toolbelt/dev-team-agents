import { generateKeyPairSync, sign } from 'node:crypto';

import { describe, expect, it } from 'vitest';

import { compareSemver, trustedReleaseUrl, verifyAndParseCliManifest } from '../src/main/integratedUpdateSecurity.js';

const { privateKey, publicKey } = generateKeyPairSync('ed25519');
const publicPem = publicKey.export({ format: 'pem', type: 'spki' }).toString();
const raw = new TextEncoder().encode(JSON.stringify({
  schema: 1, tag: 'v0.11.0', version: '0.11.0', min_app_version: '0.11.0',
  assets: { 'darwin-arm64': { name: 'devteam-cli-0.11.0-darwin-arm64.tar.gz', url: 'https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/v0.11.0/devteam-cli-0.11.0-darwin-arm64.tar.gz', size: 1024, sha256: 'a'.repeat(64) } },
}));
const signature = sign(null, raw, privateKey);

describe('signed CLI release manifest', () => {
  it('verifies bytes before parsing and returns only validated fields', () => {
    expect(verifyAndParseCliManifest(raw, signature, publicPem)).toMatchObject({ version: '0.11.0', minAppVersion: '0.11.0' });
  });

  it('fails closed for changed bytes, missing key and untrusted origins', () => {
    expect(() => verifyAndParseCliManifest(new TextEncoder().encode('{}'), signature, publicPem)).toThrow('update_manifest_signature_invalid');
    expect(() => verifyAndParseCliManifest(raw, signature, undefined)).toThrow('update_public_key_missing');
    expect(trustedReleaseUrl('https://github.com.evil.example/x')).toBe(false);
  });

  it('uses semver precedence for compatibility and downgrade guards', () => {
    expect(compareSemver('0.11.0', '0.10.9')).toBeGreaterThan(0);
    expect(compareSemver('0.11.0-alpha.1', '0.11.0')).toBeLessThan(0);
  });
});
