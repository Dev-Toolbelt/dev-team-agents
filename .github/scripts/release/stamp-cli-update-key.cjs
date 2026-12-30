const { writeFileSync } = require('node:fs');
const { ed25519PublicKey } = require('./ed25519-public-key.cjs');

const [target] = process.argv.slice(2);
const secret = process.env.CLI_UPDATE_PUBLIC_KEY;
const subject = process.env.WIN_SIGNER_PUBLISHER;
if (!target || !secret) throw new Error('CLI_UPDATE_PUBLIC_KEY and target path are required');
// Re-exported from the parsed key, so what is embedded is exactly what was validated.
const pem = ed25519PublicKey(secret, 'CLI_UPDATE_PUBLIC_KEY').export({ type: 'spki', format: 'pem' });
writeFileSync(target, `/** Generated in the signed release working copy. */\nexport const CLI_UPDATE_PUBLIC_KEY: string | undefined = ${JSON.stringify(pem)};\nexport const WINDOWS_CLI_SIGNER_SUBJECT: string | undefined = ${JSON.stringify(subject || undefined)};\n`);
