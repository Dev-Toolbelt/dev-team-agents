import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { useAccountTranslator } from './strings.js';

interface Editing {
  readonly openId: string | null;
  /** Row `id` asks to open; a dirty row that is open keeps the turn until the person decides. */
  readonly request: (id: string) => void;
  readonly close: (id: string) => void;
  readonly pendingId: string | null;
  readonly resolvePending: (discard: boolean) => void;
  readonly markDirty: (id: string, dirty: boolean) => void;
  /** The open row has a call in flight: nothing may displace it until it settles. */
  readonly busyId: string | null;
  readonly markBusy: (id: string, busy: boolean) => void;
}

const EditingContext = createContext<Editing | null>(null);

/**
 * One row of the profile is open at a time. Opening another closes the current one at once,
 * unless the person has typed something in it: then the open row asks, inline, whether to
 * discard it (`window.confirm` has no place in a desktop window that tests cannot see).
 */
export function EditingProvider({ children }: { children: ReactNode }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const dirty = useRef(new Set<string>());

  const request = useCallback(
    (id: string) => {
      // A row's form unmounts when it closes, and an unmounted caller drops its call's result.
      if (openId !== null && openId !== id && busyId === openId) return;
      if (openId === null || openId === id || !dirty.current.has(openId)) {
        setOpenId(id);
        setPendingId(null);
      } else {
        setPendingId(id);
      }
    },
    [openId, busyId],
  );
  const close = useCallback((id: string) => {
    dirty.current.delete(id);
    setOpenId((current) => (current === id ? null : current));
    setPendingId(null);
  }, []);
  const markDirty = useCallback((id: string, isDirty: boolean) => {
    if (isDirty) dirty.current.add(id);
    else dirty.current.delete(id);
  }, []);
  const markBusy = useCallback((id: string, busy: boolean) => {
    setBusyId((current) => (busy ? id : current === id ? null : current));
  }, []);
  const resolvePending = useCallback(
    (discard: boolean) => {
      if (discard && busyId !== null) return;
      if (discard && pendingId !== null) {
        if (openId !== null) dirty.current.delete(openId);
        setOpenId(pendingId);
      }
      setPendingId(null);
    },
    [openId, pendingId, busyId],
  );

  const value = useMemo(
    () => ({
      openId,
      request,
      close,
      pendingId,
      resolvePending,
      markDirty,
      busyId,
      markBusy,
    }),
    [openId, request, close, pendingId, resolvePending, markDirty, busyId, markBusy],
  );
  return <EditingContext.Provider value={value}>{children}</EditingContext.Provider>;
}

function useEditing(): Editing {
  const value = useContext(EditingContext);
  if (value === null) throw new Error('SettingRow needs an EditingProvider');
  return value;
}

interface RowApi {
  readonly close: () => void;
  /** The open form tells whether the person typed anything, so switching rows can ask first. */
  readonly setDirty: (dirty: boolean) => void;
  /** The form's call is in flight; see `useRowBusy`. */
  readonly setBusy: (busy: boolean) => void;
}

const RowContext = createContext<RowApi | null>(null);

/** For the form inside a `SettingRow`: close the row, and report unsaved typing. */
export function useRow(): RowApi {
  const value = useContext(RowContext);
  if (value === null) throw new Error('useRow needs a SettingRow');
  return value;
}

/** For the form inside a row: while its call is in flight the row cannot be displaced. */
export function useRowBusy(busy: boolean): void {
  const { setBusy } = useRow();
  useEffect(() => {
    setBusy(busy);
    return () => setBusy(false);
  }, [busy, setBusy]);
}

/**
 * label / value / action. At rest it is one line; the form (`children`) exists only while the
 * row is open. Focus goes to the form's first field on open (its `autoFocus`) and back to the
 * button that opened it on close.
 */
export function SettingRow({
  id,
  label,
  value,
  actionLabel,
  actionName,
  actionDisabled = false,
  actionTitle,
  actions,
  note,
  keepValueOpen = false,
  children,
}: {
  id: string;
  label: string;
  value: ReactNode;
  /** Visible text of the opening button; omit it for a row whose `actions` are its own buttons. */
  actionLabel?: string;
  /** Full accessible name when the visible text is short ("Edit" for "Edit display name"). */
  actionName?: string;
  actionDisabled?: boolean;
  actionTitle?: string;
  /** Row-level buttons that are not an edit form (link / unlink). */
  actions?: ReactNode;
  /** A result message that belongs to the row at rest. */
  note?: ReactNode;
  /** Keep the value line while the row is open (a warning the form does not repeat). */
  keepValueOpen?: boolean;
  children?: ReactNode;
}) {
  const t = useAccountTranslator();
  const editing = useEditing();
  const labelId = useId();
  const open = editing.openId === id;
  const opener = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // Focus returns to the opener only when the row closed by its own action. A row displaced
  // by another one leaves the focus where the new form put it.
  const closedByItself = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open && closedByItself.current) opener.current?.focus();
    if (!open) closedByItself.current = false;
    wasOpen.current = open;
  }, [open]);

  const api = useMemo<RowApi>(
    () => ({
      close: () => {
        closedByItself.current = true;
        editing.close(id);
      },
      setDirty: (dirty) => editing.markDirty(id, dirty),
      setBusy: (busy) => editing.markBusy(id, busy),
    }),
    // `editing` changes with every open/dirty/busy change; the callbacks used here are stable.
    [editing.close, editing.markDirty, editing.markBusy, id],
  );

  return (
    <div className="grid grid-cols-1 gap-x-4 gap-y-1 border-t px-4 py-3 first:border-t-0 min-[700px]:grid-cols-[150px_1fr_auto] min-[700px]:items-center">
      <div id={labelId} className="text-[13px] text-muted-foreground">
        {label}
      </div>
      <div className="min-w-0 text-sm text-foreground">
        {open && !keepValueOpen ? null : value}
        {note !== undefined && note !== null ? <div className="mt-0.5">{note}</div> : null}
      </div>
      <div className="flex flex-wrap items-center gap-2 min-[700px]:justify-end">
        {actionLabel !== undefined && !open ? (
          <Button
            ref={opener}
            variant="outline"
            size="sm"
            className="max-[700px]:h-10"
            aria-label={actionName}
            aria-describedby={labelId}
            disabled={actionDisabled}
            title={actionTitle}
            onClick={() => editing.request(id)}
          >
            {actionLabel}
          </Button>
        ) : null}
        {actions}
      </div>
      {open ? (
        <div className="col-span-full space-y-3 pt-2">
          {editing.pendingId !== null ? (
            <div
              role="alertdialog"
              aria-label={t('profile.discardAsk')}
              className="flex flex-wrap items-center gap-2 rounded-md border bg-muted/50 px-3 py-2 text-sm"
            >
              <span className="mr-auto">{t('profile.discardAsk')}</span>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={editing.busyId !== null}
                onClick={() => editing.resolvePending(true)}
              >
                {t('profile.discard')}
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => editing.resolvePending(false)}>
                {t('profile.keepEditing')}
              </Button>
            </div>
          ) : null}
          <RowContext.Provider value={api}>{children}</RowContext.Provider>
        </div>
      ) : null}
    </div>
  );
}

/** A titled group of rows, one `Card`-looking block per group. */
export function SettingGroup({
  id,
  title,
  danger = false,
  children,
}: {
  id: string;
  title: string;
  danger?: boolean;
  children: ReactNode;
}) {
  const headingId = `${id}-heading`;
  return (
    <section id={id} aria-labelledby={headingId} className="scroll-mt-4 space-y-2">
      <h3 id={headingId} className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
        {title}
      </h3>
      <div className={`overflow-hidden rounded-xl border bg-card ${danger ? 'border-destructive/40' : ''}`}>{children}</div>
    </section>
  );
}

/** A text the row at rest keeps for a few seconds (a saved name, a changed email). */
export function useFlash(ms = 4000): readonly [string | null, (message: string | null) => void] {
  const [message, setMessage] = useState<string | null>(null);
  useEffect(() => {
    if (message === null) return undefined;
    const timer = setTimeout(() => setMessage(null), ms);
    return () => clearTimeout(timer);
  }, [message, ms]);
  return [message, setMessage];
}
