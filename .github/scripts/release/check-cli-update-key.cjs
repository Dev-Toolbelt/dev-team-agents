// The committed update trust key (stamped into the Mac build by helpers/mac-release.sh) and
// the CLI_UPDATE_PUBLIC_KEY secret (stamped into the Windows build) must be the same key.
const { readFileSync } = require('node:fs');
const { ed25519PublicKey } = require('./ed25519-public-key.cjs');

const [file] = process.argv.slice(2);
const secret = process.env.CLI_UPDATE_PUBLIC_KEY;
if (!file || !secret) throw new Error('CLI_UPDATE_PUBLIC_KEY and the committed key path are required');
const der = (text, label) => ed25519PublicKey(text, label).export({ type: 'spki', format: 'der' });
if (!der(readFileSync(file, 'utf8'), file).equals(der(secret, 'CLI_UPDATE_PUBLIC_KEY'))) {
  process.stderr.write(`::error::${file} differs from the CLI_UPDATE_PUBLIC_KEY secret.\n`);
  process.exit(1);
}
process.stdout.write(`check-cli-update-key: ${file} matches the secret\n`);
