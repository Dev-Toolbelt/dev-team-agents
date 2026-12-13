const { createPublicKey } = require('node:crypto');
const { writeFileSync } = require('node:fs');
const [target] = process.argv.slice(2);
const pem = process.env.CLI_UPDATE_PUBLIC_KEY;
const subject = process.env.WIN_SIGNER_PUBLISHER;
if (!target || !pem) throw new Error('CLI_UPDATE_PUBLIC_KEY and target path are required');
if (createPublicKey(pem).asymmetricKeyType !== 'ed25519') throw new Error('CLI_UPDATE_PUBLIC_KEY must be an Ed25519 public key');
writeFileSync(target, `/** Generated in the signed release working copy. */\nexport const CLI_UPDATE_PUBLIC_KEY: string | undefined = ${JSON.stringify(pem)};\nexport const WINDOWS_CLI_SIGNER_SUBJECT: string | undefined = ${JSON.stringify(subject || undefined)};\n`);
