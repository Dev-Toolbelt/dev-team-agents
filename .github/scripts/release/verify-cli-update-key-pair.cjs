const { createPrivateKey, createPublicKey } = require('node:crypto');
const { ed25519PublicKey } = require('./ed25519-public-key.cjs');

const privatePem = process.env.CLI_UPDATE_SIGNING_PRIVATE_KEY;
const publicPem = process.env.CLI_UPDATE_PUBLIC_KEY;
if (!privatePem || !publicPem) throw new Error('CLI update signing private key and embedded public key are required');
const privateKey = createPrivateKey(privatePem);
const publicKey = ed25519PublicKey(publicPem, 'CLI_UPDATE_PUBLIC_KEY');
if (privateKey.asymmetricKeyType !== 'ed25519' || publicKey.asymmetricKeyType !== 'ed25519') throw new Error('CLI update keys must both be Ed25519');
const derived = createPublicKey(privateKey).export({ format: 'der', type: 'spki' });
const supplied = publicKey.export({ format: 'der', type: 'spki' });
if (!derived.equals(supplied)) throw new Error('CLI update signing private key does not match embedded public key');
