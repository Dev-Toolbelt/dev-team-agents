/**
 * Check `electron-builder.yml` against electron-builder's own config schema, the check
 * that rejected the 0.8.0 release ("unknown property 'zip'") only once the tag was built.
 *
 * Parses the file with the same `js-yaml` electron-builder loads and calls its
 * `validateConfiguration`, so no signing, packaging or network is involved. An optional
 * path argument lets a test point it at a copy.
 *
 * COUPLING: `js-yaml` and `builder-util` are not declared dependencies of this app. They are
 * resolved from electron-builder 26.17.0's own tree (through `app-builder-lib`), so this uses
 * the same copies electron-builder does. The deep import `app-builder-lib/out/util/config/config`
 * is not public API: an electron-builder bump that moves it fails this check loudly, and the
 * fix is to update the import.
 *
 * SCOPE: it validates the raw file only. A config with `extends` is refused until the script
 * learns to merge it first.
 */
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { runScript } from './release-artifacts.mjs';

const require = createRequire(import.meta.url);
const builderRequire = createRequire(require.resolve('app-builder-lib/package.json'));
const { validateConfiguration } = builderRequire('./out/util/config/config');
const { DebugLogger } = builderRequire('builder-util');
const { load } = builderRequire('js-yaml');

const defaultConfig = fileURLToPath(new URL('../electron-builder.yml', import.meta.url));

await runScript('validate-builder-config', async () => {
  const path = resolve(process.argv[2] ?? defaultConfig);
  const config = load(readFileSync(path, 'utf8'));
  if (config === null || typeof config !== 'object' || Array.isArray(config)) {
    throw new Error(`${path} is not a YAML mapping`);
  }
  if ('extends' in config) {
    throw new Error(
      `${path} uses \`extends\`: this check validates the raw file only and must learn to merge \`extends\` first`,
    );
  }
  await validateConfiguration(config, new DebugLogger(false));
  process.stdout.write(`validate-builder-config: ${path} matches the electron-builder schema\n`);
});
