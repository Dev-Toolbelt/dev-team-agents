// The one reading of the update trust key shared by the check and the stamp. createPublicKey()
// also accepts a PRIVATE key and derives its public half, so the text is matched first.
const { createPublicKey } = require('node:crypto');

const BLOCK = /^-----BEGIN PUBLIC KEY-----\r?\n((?:[A-Za-z0-9+/=]+\r?\n)+)-----END PUBLIC KEY-----$/;

/**
 * The key object of a text that is one Ed25519 `PUBLIC KEY` block and nothing else.
 * The error names `label` only: never the value, and never OpenSSL's message.
 */
function ed25519PublicKey(text, label) {
  const refuse = () => {
    throw new Error(`${label} must be an Ed25519 public key in one PUBLIC KEY PEM block and nothing else`);
  };
  const match = BLOCK.exec(text.trim());
  if (!match) refuse();
  const der = Buffer.from(match[1].replace(/\s/g, ''), 'base64');
  let key;
  try {
    key = createPublicKey({ key: der, format: 'der', type: 'spki' });
  } catch {
    refuse();
  }
  // The second test refuses bytes after the key inside the block.
  if (key.asymmetricKeyType !== 'ed25519' || !key.export({ type: 'spki', format: 'der' }).equals(der)) refuse();
  return key;
}

module.exports = { ed25519PublicKey };
