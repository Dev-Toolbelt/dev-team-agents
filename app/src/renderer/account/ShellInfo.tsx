import { createContext, useContext, type ReactNode } from 'react';

import { isPrerelease } from '../../shared/appVersion.js';
import type { BuildInfo, CliResolution } from '../../shared/api.js';

interface ShellInfo {
  readonly build: BuildInfo | null;
  readonly resolution: CliResolution | null;
}

const ShellInfoContext = createContext<ShellInfo>({
  build: null,
  resolution: null,
});

/** What the footer used to show (app and harness versions), for the layouts that have no footer. */
export function ShellInfoProvider({ build, resolution, children }: ShellInfo & { children: ReactNode }) {
  return <ShellInfoContext.Provider value={{ build, resolution }}>{children}</ShellInfoContext.Provider>;
}

/** `app 0.9.0 beta · harness 2.54.0`; null until the build is known. */
export function VersionLine({ className }: { className?: string }) {
  const { build, resolution } = useContext(ShellInfoContext);
  if (build === null) return null;
  const harness = resolution !== null && resolution.found ? `harness ${resolution.cli.storeVersion ?? 'not installed'}` : null;
  const app = `app ${build.appVersion}${isPrerelease(build.appVersion) ? ' beta' : ''}`;
  return <p className={className}>{harness === null ? app : `${app} · ${harness}`}</p>;
}
