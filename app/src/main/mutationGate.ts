/** Serializes ordinary operations against the updater without cancelling active work. */
export class MutationGate {
  private active = 0;
  private phase: 'open' | 'draining' | 'exclusive' = 'open';
  private readonly waiters: (() => void)[] = [];

  public tryEnter(continuation = false): (() => void) | null {
    // An existing workflow may need an answer before it can end. Only that continuation
    // may enter while draining; no operation may enter after exclusivity is granted.
    if (this.phase !== 'open' && !(continuation && this.phase === 'draining' && this.active > 0)) return null;
    this.active += 1;
    let released = false;
    return () => {
      if (released) return;
      released = true;
      this.active -= 1;
      if (this.active === 0 && this.phase === 'draining') {
        this.phase = 'exclusive';
        for (const resolve of this.waiters.splice(0)) resolve();
      }
    };
  }

  public async acquireExclusive(): Promise<boolean> {
    if (this.phase !== 'open') return false;
    this.phase = this.active === 0 ? 'exclusive' : 'draining';
    if (this.active !== 0) await new Promise<void>((resolve) => this.waiters.push(resolve));
    return true;
  }

  public releaseExclusive(): void { this.phase = 'open'; }
  public isExclusive(): boolean { return this.phase !== 'open'; }
}

/** Keep App-local work after a CLI call inside the same ordinary-operation lifetime. */
export async function withMutationReservation<T>(enter: ((continuation?: boolean) => (() => void) | null) | undefined, run: () => T | Promise<T>, continuation = false): Promise<T> {
  const release = enter?.(continuation);
  if (enter !== undefined && release === null) throw new Error('update_mutation_busy');
  try { return await run(); }
  finally { release?.(); }
}
