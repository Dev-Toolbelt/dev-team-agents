import { Check, ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, Copy, CopyPlus, FolderInput, FolderPlus, GripVertical, KeyRound, Lock, LockOpen, Pencil, Plus, Search, ShieldAlert, ShieldCheck, Trash2, TriangleAlert } from 'lucide-react';
import { useEffect, useRef, useState, type ComponentProps, type DragEvent, type ReactNode, type RefObject } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { CREDENTIALS_CLIPBOARD_CLEAR_SECONDS, CREDENTIALS_STORED_PENDING, type CredentialsSecretLeaf } from '../../shared/api.js';
import type { Translate } from '../../shared/i18n/index.js';
import { SELECT_CLASS } from '../formStyles.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import {
  coerce,
  editProblem,
  isContainer,
  isRecord,
  isReserved,
  isSecretLeaf,
  markedIn,
  moveTargets,
  pointerOf,
  productionAt,
  referenceProblem,
  secretValueProblem,
  scalarText,
  searchHits,
  valueAt,
  type Doc,
  type Edit,
  type Path,
} from './document.js';

/** A DOM id for a pointer. Injective: `/` reads as `-` and every other symbol is spelled out. */
const slug = (pointer: string): string =>
  `cred${pointer.replace(/[^A-Za-z0-9/]/g, (char) => `_${char.charCodeAt(0).toString(16)}_`).replace(/\//g, '-')}`;

/** How long the copy button shows its check mark. */
const COPIED_MS = 2000;

const labelOf = (path: Path, t: Translate): string => path.map(String).join(' › ') || t('integrations.cred.theFile');

/**
 * A ghost button with a tooltip. `label` is the accessible name, naming the row it acts on;
 * `hint` is the shorter text the tooltip shows. `danger` paints it red.
 */
function IconAction({
  label,
  hint,
  disabled,
  danger = false,
  className,
  children,
  onClick,
  ...rest
}: {
  label: string;
  hint: string;
  disabled?: boolean;
  danger?: boolean;
  className?: string;
  children: ReactNode;
  onClick: () => void;
} & Pick<ComponentProps<'button'>, 'aria-expanded' | 'aria-controls'>) {
  return (
    <Hint content={hint}>
      {/* A disabled button gets no pointer events, so the tooltip hangs on this wrapper. */}
      <span className="inline-flex">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          aria-label={label}
          className={cn(danger && 'text-destructive hover:bg-destructive/10 hover:text-destructive', className)}
          onClick={onClick}
          {...rest}
        >
          {children}
        </Button>
      </span>
    </Hint>
  );
}

interface Bulk {
  readonly open: boolean;
}

interface Ctx {
  doc: Doc;
  disabled: boolean;
  hits: ReadonlySet<string> | null;
  /** The last "Expand all" / "Collapse all", which every group follows until toggled by hand. */
  bulk: Bulk | null;
  onEdit: (edit: Edit) => void;
  onProblem: (pointer: string, problem: string | null) => void;
  /** Copies a stored secret to the clipboard; resolves whether it did. */
  onCopySecret: (pointer: string) => Promise<boolean>;
  /** Why copying is unavailable right now, or `null`. */
  copyBlocked: string | null;
  /** Asks to move one plaintext secret out of the file (ADR-0053); the screen confirms first. */
  onSecureNow: (pointer: string) => void;
  /** Why securing is unavailable right now, or `null`. */
  secureBlocked: string | null;
  /** Pointers holding a typed secret or reference not saved yet. */
  pending: ReadonlySet<string>;
  /** Drops the typed secret or reference waiting for `pointer`. */
  onForget: (pointer: string) => void;
  /** The row being dragged: one drag crosses the nested lists, and only siblings accept it. */
  dragged: RefObject<Path | null>;
}

/**
 * The credentials file as a free-form tree (ADR-0024): any group or field can be added, renamed,
 * nested or removed. Two reserved keys are drawn as controls, never as fields: `$secrets` (which
 * keys of an object are secret, toggled per field) and `$production` (set per group, inherited).
 */
export function CredentialsEditor({
  doc,
  disabled,
  onEdit,
  onProblem,
  onCopySecret,
  copyBlocked,
  onSecureNow,
  secureBlocked,
  pending,
  onForget,
}: {
  doc: Doc;
  disabled: boolean;
  onEdit: (edit: Edit) => void;
  onProblem: (pointer: string, problem: string | null) => void;
  onCopySecret: (pointer: string) => Promise<boolean>;
  copyBlocked: string | null;
  onSecureNow: (pointer: string) => void;
  secureBlocked: string | null;
  pending: ReadonlySet<string>;
  onForget: (pointer: string) => void;
}) {
  const t = useT();
  const [query, setQuery] = useState('');
  const [bulk, setBulk] = useState<Bulk | null>(null);
  const dragged = useRef<Path | null>(null);
  const hits = searchHits(doc, query);
  const ctx: Ctx = { doc, disabled, hits, bulk, onEdit, onProblem, onCopySecret, copyBlocked, onSecureNow, secureBlocked, pending, onForget, dragged };
  const empty = hits !== null && hits.size === 0;
  const hasGroups = Object.entries(doc).some(([key, value]) => !isReserved(key) && isContainer(value));
  // A search opens every group it matches, so neither action would change what is drawn.
  const searching = hits !== null;
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-1">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            type="search"
            value={query}
            placeholder={t('integrations.cred.searchPlaceholder')}
            aria-label={t('integrations.cred.searchLabel')}
            className="pl-8"
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
        {hasGroups ? (
          <>
            <IconAction
              label={t('integrations.cred.expandAllLabel')}
              hint={searching ? t('integrations.cred.clearSearchFirst') : t('integrations.cred.expandAll')}
              disabled={searching}
              onClick={() => setBulk({ open: true })}
            >
              <ChevronsUpDown aria-hidden="true" />
            </IconAction>
            <IconAction
              label={t('integrations.cred.collapseAllLabel')}
              hint={searching ? t('integrations.cred.clearSearchFirst') : t('integrations.cred.collapseAll')}
              disabled={searching}
              onClick={() => setBulk({ open: false })}
            >
              <ChevronsDownUp aria-hidden="true" />
            </IconAction>
          </>
        ) : null}
      </div>
      {empty ? <p className="text-sm text-muted-foreground">{t('integrations.cred.noMatch', { query: query.trim() })}</p> : null}
      <Children ctx={ctx} path={[]} node={doc} depth={0} />
      {hits === null ? <AddControls ctx={ctx} parent={[]} /> : null}
    </div>
  );
}

function Children({ ctx, path, node, depth }: { ctx: Ctx; path: Path; node: unknown; depth: number }) {
  const t = useT();
  const scoped = useScopedId();
  const entries: [string | number, unknown][] = Array.isArray(node)
    ? node.map((item, index) => [index, item])
    : isRecord(node)
      ? Object.entries(node).filter(([key]) => !isReserved(key))
      : [];
  const shown = entries.filter(([key]) => ctx.hits === null || ctx.hits.has(pointerOf([...path, key])));
  const [drop, setDrop] = useState<{ key: string | number; side: DropSide } | null>(null);
  const [refocus, setRefocus] = useState<string | null>(null);
  // A list item changes index when it moves, so keyboard focus has to follow it by hand.
  useEffect(() => {
    if (refocus === null) return;
    document.getElementById(scoped(`${slug(refocus)}-drag`))?.focus();
    setRefocus(null);
  }, [refocus, scoped]);
  const keys = entries.map(([key]) => key);
  const isList = Array.isArray(node);
  // JavaScript always lists integer-like object keys first, so their order cannot be drawn.
  const reorderable = ctx.hits === null && keys.length > 1 && (isList || !keys.some((key) => /^(0|[1-9]\d*)$/.test(String(key))));
  // Pending writes are tracked by pointer, and moving a list item changes the pointers around it.
  const reorderBlocked = ctx.disabled || (isList && ctx.pending.size > 0);
  // List rows are keyed by index: a new generation stops local state staying at the old index.
  const [generation, setGeneration] = useState(0);
  const [announcement, setAnnouncement] = useState('');
  const place = (key: string | number, before: string | number | null): void => {
    ctx.onEdit({ kind: 'reorder', path: [...path, key], before: before === null ? null : [...path, before] });
    if (isList) setGeneration((current) => current + 1);
  };
  const step = (key: string | number, delta: -1 | 1): void => {
    const at = keys.indexOf(key);
    const landing = at + delta;
    if (landing < 0 || landing >= keys.length) return;
    place(key, delta === -1 ? (keys[landing] ?? null) : (keys[at + 2] ?? null));
    setRefocus(pointerOf([...path, isList ? landing : key]));
    setAnnouncement(t('integrations.cred.moved', { name: labelOf([...path, key], t), position: landing + 1, total: keys.length }));
  };
  const accepts = (): boolean => {
    const source = ctx.dragged.current;
    return reorderable && !reorderBlocked && source !== null && pointerOf(source.slice(0, -1)) === pointerOf(path);
  };
  const endDrag = (): void => {
    ctx.dragged.current = null;
    setDrop(null);
  };
  const onDragOver = (event: DragEvent<HTMLLIElement>, key: string | number): void => {
    if (!accepts()) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    const box = event.currentTarget.getBoundingClientRect();
    const side: DropSide = event.clientY < box.top + box.height / 2 ? 'before' : 'after';
    if (drop?.key !== key || drop.side !== side) setDrop({ key, side });
  };
  const onDrop = (event: DragEvent<HTMLLIElement>): void => {
    if (!accepts()) return;
    event.preventDefault();
    const source = ctx.dragged.current?.[path.length];
    if (source !== undefined && drop !== null) {
      place(source, drop.side === 'before' ? drop.key : (keys[keys.indexOf(drop.key) + 1] ?? null));
    }
    endDrag();
  };
  const handleFor = (row: string | number): ReactNode =>
    reorderable ? (
      <DragHandle
        path={[...path, row]}
        disabled={reorderBlocked}
          blockedByPending={!ctx.disabled && reorderBlocked}
        onStart={() => {
          ctx.dragged.current = [...path, row];
        }}
        onEnd={endDrag}
        onStep={(delta) => step(row, delta)}
      />
    ) : null;
  if (shown.length === 0 && ctx.hits === null) return <p className="text-sm text-muted-foreground">{t('integrations.cred.empty')}</p>;
  return (
    <>
      <span className="sr-only" role="status">
      {announcement}
    </span>
      <ul className="space-y-2" role="list">
        {shown.map(([key, value], index) => {
          // Alternate rows over what is shown (a search filters the list), so neighbours stay
          // apart at a glance; counted per list, so a group's own rows start over.
          const stripe = index % 2 === 1 ? 'odd' : 'even';
          return (
            <li
              key={isList ? `${generation}:${key}` : String(key)}
              data-stripe={stripe}
              className="relative"
              onDragOver={(event) => onDragOver(event, key)}
              onDragLeave={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDrop(null);
              }}
              onDrop={onDrop}
            >
              {drop?.key === key ? (
                <span
                  aria-hidden="true"
                  data-testid="credentials-drop-line"
                  className={cn('pointer-events-none absolute inset-x-0 z-10 h-0.5 rounded bg-primary', drop.side === 'before' ? '-top-1' : '-bottom-1')}
                />
              ) : null}
              {isContainer(value) ? (
                <Group ctx={ctx} path={[...path, key]} node={value} depth={depth} stripe={stripe} handle={handleFor(key)} />
              ) : (
                <Field ctx={ctx} path={[...path, key]} value={value} stripe={stripe} handle={handleFor(key)} />
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}

type Stripe = 'odd' | 'even';
type DropSide = 'before' | 'after';

/** Only this grip starts a drag, so selecting text in a field never does. */
const DRAG_TYPE = 'application/x-devteam-credential-row';

function DragHandle({
  path,
  disabled,
  blockedByPending,
  onStart,
  onEnd,
  onStep,
}: {
  path: Path;
  disabled: boolean;
  blockedByPending: boolean;
  onStart: () => void;
  onEnd: () => void;
  onStep: (delta: -1 | 1) => void;
}) {
  const t = useT();
  const scoped = useScopedId();
  return (
    <Hint content={blockedByPending ? t('integrations.cred.dragBlocked') : t('integrations.cred.dragHint')}>
      <span className="inline-flex">
        <Button
          id={scoped(`${slug(pointerOf(path))}-drag`)}
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          draggable={!disabled}
          aria-label={t('integrations.cred.reorderLabel', { name: labelOf(path, t) })}
          aria-keyshortcuts="ArrowUp ArrowDown"
          className="h-7 cursor-grab px-1 text-muted-foreground active:cursor-grabbing"
          onDragStart={(event) => {
            onStart();
            event.dataTransfer.effectAllowed = 'move';
            event.dataTransfer.setData(DRAG_TYPE, pointerOf(path));
            const row = event.currentTarget.closest('li');
            if (row !== null) event.dataTransfer.setDragImage(row, 12, 12);
          }}
          onDragEnd={onEnd}
          onKeyDown={(event) => {
            if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
            event.preventDefault();
            onStep(event.key === 'ArrowUp' ? -1 : 1);
          }}
        >
          <GripVertical aria-hidden="true" />
        </Button>
      </span>
    </Hint>
  );
}

/** The second, fourth… row of a list: a faint tint, the same in both schemes through `--muted`. */
const STRIPE_CLASS: Readonly<Record<Stripe, string>> = { odd: 'bg-muted/40', even: 'bg-transparent' };

function Group({
  ctx,
  path,
  node,
  depth,
  stripe = 'even',
  handle,
}: {
  ctx: Ctx;
  path: Path;
  node: Record<string, unknown> | unknown[];
  depth: number;
  stripe?: Stripe;
  handle?: ReactNode;
}) {
  const t = useT();
  const [open, setOpen] = useState(ctx.bulk?.open ?? depth < 2);
  // A fresh object per click, so repeating an action still reaches a group toggled by hand since.
  useEffect(() => {
    if (ctx.bulk !== null) setOpen(ctx.bulk.open);
  }, [ctx.bulk]);
  const expanded = open || ctx.hits !== null;
  const scoped = useScopedId();
  const id = scoped(slug(pointerOf(path)));
  const production = productionAt(ctx.doc, path);
  const isList = Array.isArray(node);
  return (
    <section aria-labelledby={`${id}-name`} className={cn('rounded-lg border', STRIPE_CLASS[stripe])}>
      <div className="flex flex-wrap items-center gap-2 px-3 py-2">
        {handle}
        <IconAction
          label={t(expanded ? 'integrations.cred.collapseLabel' : 'integrations.cred.expandLabel', { name: labelOf(path, t) })}
          hint={expanded ? t('integrations.cred.collapse') : t('integrations.cred.expand')}
          className="h-7 px-1"
          aria-expanded={expanded}
          aria-controls={`${id}-body`}
          onClick={() => setOpen(!open)}
        >
          {expanded ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
        </IconAction>
        <KeyName path={path} id={`${id}-name`} />
        <span className="text-xs text-muted-foreground">{isList ? t('integrations.cred.listCount', { count: node.length }) : t('integrations.cred.group')}</span>
        {production.own || production.inherited ? (
          <Badge variant="destructive">{production.own ? t('integrations.cred.production') : t('integrations.cred.productionInherited')}</Badge>
        ) : null}
        <div className="ml-auto flex items-center gap-2">
          {!isList ? (
            <label className="flex items-center gap-1.5 text-xs">
              <Switch
                checked={production.own}
                disabled={ctx.disabled}
                aria-label={t('integrations.cred.isProduction', { name: labelOf(path, t) })}
                onCheckedChange={(on) => ctx.onEdit({ kind: 'production', path, on })}
              />
              {t('integrations.cred.production')}
            </label>
          ) : null}
          <RowActions ctx={ctx} path={path} />
        </div>
      </div>
      {expanded ? (
        <div id={`${id}-body`} className="space-y-3 border-t px-3 py-3">
          <Children ctx={ctx} path={path} node={node} depth={depth + 1} />
          {ctx.hits === null ? <AddControls ctx={ctx} parent={path} /> : null}
        </div>
      ) : null}
    </section>
  );
}

function Field({ ctx, path, value, stripe = 'even', handle }: { ctx: Ctx; path: Path; value: unknown; stripe?: Stripe; handle?: ReactNode }) {
  const scoped = useScopedId();
  const id = scoped(slug(pointerOf(path)));
  const key = path[path.length - 1];
  const markedHere = typeof key === 'string' && markedIn(valueAt(ctx.doc, path.slice(0, -1))).has(key);
  const hidden = isSecretLeaf(value) || markedHere;
  return (
    <div className={cn('-mx-2 flex flex-wrap items-center gap-2 rounded-md px-2 py-1', STRIPE_CLASS[stripe])}>
      {handle}
      <div className="w-48 min-w-0 shrink-0">
        <KeyName path={path} id={`${id}-name`} />
      </div>
      <div className="min-w-0 flex-1">
        {hidden ? (
          <SecretField
            ctx={ctx}
            path={path}
            id={id}
            isSet={isSecretLeaf(value) ? value.set : value !== '' && value !== null}
            leaf={isSecretLeaf(value) ? value : null}
          />
        ) : typeof value === 'boolean' ? (
          <Switch
            id={id}
            checked={value}
            disabled={ctx.disabled}
            aria-labelledby={`${id}-name`}
            onCheckedChange={(checked) => ctx.onEdit({ kind: 'value', path, value: checked })}
          />
        ) : (
          <TextField ctx={ctx} path={path} id={id} value={value} />
        )}
      </div>
      <SecretToggle ctx={ctx} path={path} value={value} markedHere={markedHere} />
      <RowActions ctx={ctx} path={path} />
    </div>
  );
}

function TextField({ ctx, path, id, value }: { ctx: Ctx; path: Path; id: string; value: unknown }) {
  const t = useT();
  const shown = scalarText(value);
  const [text, setText] = useState(shown);
  const [invalid, setInvalid] = useState(false);
  // Derived from the text typed, so it reads in the language shown now.
  const problem = invalid ? coerce(text, value, t).problem : null;
  const pointer = pointerOf(path);
  // A reload or an undo changes the value from outside: follow it unless the field holds an error.
  useEffect(() => {
    if (problem === null) setText(shown);
  }, [shown, problem]);
  return (
    <div className="space-y-1">
      <Input
        id={id}
        value={text}
        disabled={ctx.disabled}
        spellCheck={false}
        placeholder={value === null ? String(value) : undefined}
        aria-labelledby={`${id}-name`}
        aria-invalid={problem !== null || undefined}
        aria-describedby={problem !== null ? `${id}-error` : undefined}
        className="font-mono"
        onChange={(event) => {
          const next = event.target.value;
          setText(next);
          const parsed = coerce(next, value, t);
          setInvalid(parsed.problem !== null);
          ctx.onProblem(pointer, parsed.problem);
          if (parsed.problem === null) ctx.onEdit({ kind: 'value', path, value: parsed.value });
        }}
      />
      {problem !== null ? (
        <p id={`${id}-error`} role="alert" className="text-xs text-destructive">
          {problem}
        </p>
      ) : null}
    </div>
  );
}

/** Backends and managers that keep a value out of the file, encrypted (as opposed to `insecure`). */
const SECURE_STORES: ReadonlySet<string> = new Set(['keychain', 'dpapi', 'op', 'bw']);

/** What `stored` says about where a secret lives, in words; `null` when the view did not say. */
function storedLabel(stored: string | null | undefined, t: Translate): string | null {
  if (stored === undefined || stored === null) return null;
  if (stored === CREDENTIALS_STORED_PENDING) return t('integrations.cred.stored.pending');
  if (stored === 'op') return t('integrations.cred.stored.op');
  if (stored === 'bw') return t('integrations.cred.stored.bw');
  if (stored === 'insecure') return t('integrations.cred.stored.insecure');
  if (stored === 'invalid') return t('integrations.cred.stored.invalid');
  if (SECURE_STORES.has(stored)) return t('integrations.cred.stored.secure');
  return t('integrations.cred.stored.other');
}

/** Whether the secret is a list item: a list has no `$secrets`, so the CLI refuses to store a typed value there. */
const inList = (path: Path): boolean => typeof path[path.length - 1] === 'number';

/**
 * Write-only: the stored value is never shown. Typing is offered only after Replace (or Set), and
 * what is typed is stored by the CLI, never written to the file (ADR-0053). A password-manager
 * reference can be typed instead; it is not itself a secret. `leaf`: the redacted value, when
 * there is one. A value that can be copied is one held in the file as loaded (ADR-0046).
 */
function SecretField({ ctx, path, id, isSet, leaf }: { ctx: Ctx; path: Path; id: string; isSet: boolean; leaf: CredentialsSecretLeaf | null }) {
  const t = useT();
  const [mode, setMode] = useState<'view' | 'value' | 'reference'>('view');
  const [text, setText] = useState('');
  const pointer = pointerOf(path);
  const stored = leaf?.stored;
  const label = storedLabel(stored, t);
  const plaintext = isSet && stored === null;
  const listItem = inList(path);
  const pending = ctx.pending.has(pointer);
  const hadPending = useRef(false);
  // Set just before this field drops its own pending write, so the effect below can tell that
  // from a Discard, a save or a reload dropping it from outside.
  const selfForget = useRef(false);
  const forgetOwn = (): void => {
    if (pending) selfForget.current = true;
    ctx.onForget(pointer);
  };
  const finish = (): void => {
    ctx.onProblem(pointer, null);
    forgetOwn();
    setMode('view');
    setText('');
  };
  // The pending write went away from outside (Discard, a save, a reload): leave the entry form.
  useEffect(() => {
    if (hadPending.current && !pending && !selfForget.current) {
      ctx.onProblem(pointer, null);
      setMode('view');
      setText('');
    }
    if (!pending) selfForget.current = false;
    hadPending.current = pending;
  }, [pending, pointer, ctx]);
  if (mode !== 'view') {
    const reference = mode === 'reference';
    const problem = text === '' ? null : reference ? referenceProblem(text, t) : secretValueProblem(text, t);
    return (
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <Input
            id={id}
            type={reference ? 'text' : 'password'}
            value={text}
            autoFocus
            disabled={ctx.disabled}
            autoComplete={reference ? 'off' : 'new-password'}
            spellCheck={false}
            placeholder={reference ? t('integrations.cred.referencePlaceholder') : isSet ? t('integrations.cred.enterNew') : t('integrations.cred.enterValue')}
            aria-labelledby={`${id}-name`}
            aria-invalid={problem !== null || undefined}
            aria-describedby={problem !== null ? `${id}-error` : undefined}
            className="min-w-0 flex-1 font-mono"
            onChange={(event) => {
              const next = event.target.value;
              setText(next);
              // Whatever the field holds that is not valid sends nothing: the pending write is dropped.
              const invalid = next === '' ? t('integrations.cred.enterValue') : reference ? referenceProblem(next, t) : secretValueProblem(next, t);
              ctx.onProblem(pointer, invalid);
              if (invalid !== null) forgetOwn();
              else ctx.onEdit(reference ? { kind: 'reference', path, ref: next } : { kind: 'secret-value', path, value: next });
            }}
          />
          {!(reference && listItem) ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={ctx.disabled}
              aria-label={t(reference ? 'integrations.cred.typeInstead' : 'integrations.cred.useReferenceLabel', { name: labelOf(path, t) })}
              onClick={() => {
                finish();
                setMode(reference ? 'value' : 'reference');
              }}
            >
              {reference ? t('integrations.cred.typeValue') : t('integrations.cred.useReference')}
            </Button>
          ) : null}
          <Button type="button" variant="ghost" size="sm" disabled={ctx.disabled} aria-label={t('integrations.cred.cancelEditing', { name: labelOf(path, t) })} onClick={finish}>
            {t('integrations.cred.cancel')}
          </Button>
        </div>
        <p id={`${id}-error`} aria-live="polite" className="text-xs text-destructive">
          {problem}
        </p>
        {!reference ? <p className="text-xs text-muted-foreground">{t('integrations.cred.storedOnSave')}</p> : null}
      </div>
    );
  }
  const whySecure = ctx.secureBlocked;
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1.5 text-sm">
          {label !== null ? (
            <ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />
          ) : (
            <KeyRound className="size-4 text-muted-foreground" aria-hidden="true" />
          )}
          {label ?? (isSet ? t('integrations.cred.set') : t('integrations.cred.notSet'))}
        </span>
        {!listItem ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={ctx.disabled}
            aria-label={t(isSet ? 'integrations.cred.replaceLabel' : 'integrations.cred.setLabel', { name: labelOf(path, t) })}
            onClick={() => setMode('value')}
          >
            {isSet ? t('integrations.cred.replace') : t('integrations.cred.setAction')}
          </Button>
        ) : null}
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={ctx.disabled}
          aria-label={t('integrations.cred.useReferenceLabel', { name: labelOf(path, t) })}
          onClick={() => setMode('reference')}
        >
          {t('integrations.cred.useReference')}
        </Button>
        {isSet && leaf !== null && stored !== CREDENTIALS_STORED_PENDING && stored !== 'invalid' ? <CopySecret ctx={ctx} path={path} /> : null}
      </div>
      {plaintext ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-destructive">
          <TriangleAlert className="size-3.5" aria-hidden="true" />
          <span>{t('integrations.cred.plaintext')}</span>
          {!listItem ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-6 px-2 text-xs"
              disabled={ctx.disabled || whySecure !== null}
              aria-describedby={whySecure !== null ? `${id}-secure-why` : undefined}
              aria-label={t('integrations.cred.secureNowLabel', { name: labelOf(path, t) })}
              onClick={() => ctx.onSecureNow(pointer)}
            >
              {t('integrations.cred.secureNow')}
            </Button>
          ) : null}
          {!listItem && whySecure !== null ? (
            <span id={`${id}-secure-why`} className="text-muted-foreground">
              {whySecure}
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** Copies the stored value without it ever reaching this screen: the main process writes the clipboard. */
function CopySecret({ ctx, path }: { ctx: Ctx; path: Path }) {
  const t = useT();
  const [state, setState] = useState<'idle' | 'copying' | 'copied'>('idle');
  useEffect(() => {
    if (state !== 'copied') return;
    const timer = setTimeout(() => setState('idle'), COPIED_MS);
    return () => clearTimeout(timer);
  }, [state]);
  return (
    <IconAction
      label={t('integrations.cred.copyLabel', { name: labelOf(path, t) })}
      hint={ctx.copyBlocked ?? t('integrations.cred.copyHint', { seconds: CREDENTIALS_CLIPBOARD_CLEAR_SECONDS })}
      disabled={ctx.disabled || ctx.copyBlocked !== null || state === 'copying'}
      onClick={() => {
        setState('copying');
        void ctx
          .onCopySecret(pointerOf(path))
          .then((copied) => setState(copied ? 'copied' : 'idle'), () => setState('idle'));
      }}
    >
      {state === 'copied' ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
    </IconAction>
  );
}

/**
 * Mark or unmark a field as secret. A value hidden only because it looks secret can be marked but
 * never revealed from here; unmarking a marked one asks first, since the value shows after saving.
 */
function SecretToggle({ ctx, path, value, markedHere }: { ctx: Ctx; path: Path; value: unknown; markedHere: boolean }) {
  const t = useT();
  const [confirm, setConfirm] = useState(false);
  if (typeof path[path.length - 1] !== 'string') return null;
  const looksSecret = isSecretLeaf(value) && !value.marked && !markedHere;
  // A value held outside the file is always a secret: unmarking would only expose the reference.
  if (isSecretLeaf(value) && typeof value.stored === 'string') {
    const stored = value.stored;
    const words = storedLabel(stored, t) ?? t('integrations.cred.stored.other');
    const hint = SECURE_STORES.has(stored)
      ? t('integrations.cred.hintAlwaysSecret')
      : stored === 'invalid'
        ? t('integrations.cred.hintMalformed')
        : stored === CREDENTIALS_STORED_PENDING
          ? t('integrations.cred.hintMoves')
          : t('integrations.cred.hintUnencrypted');
    return (
      <IconAction label={t('integrations.cred.secretLabel', { name: labelOf(path, t), words })} hint={hint} disabled onClick={() => undefined}>
        <Lock aria-hidden="true" />
        {t('integrations.cred.secret')}
      </IconAction>
    );
  }
  if (markedHere) {
    return (
      <>
        <IconAction
          label={t('integrations.cred.unmarkLabel', { name: labelOf(path, t) })}
          hint={t('integrations.cred.unmarkHint')}
          disabled={ctx.disabled}
          onClick={() => setConfirm(true)}
        >
          <Lock aria-hidden="true" />
          {t('integrations.cred.secret')}
        </IconAction>
        <Dialog open={confirm} onOpenChange={setConfirm}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>{t('integrations.cred.unmarkTitle', { name: labelOf(path, t) })}</DialogTitle>
              <DialogDescription>{t('integrations.cred.unmarkBody')}</DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button variant="outline" onClick={() => setConfirm(false)}>
                {t('integrations.cred.keepSecret')}
              </Button>
              <Button
                variant="destructive"
                onClick={() => {
                  setConfirm(false);
                  ctx.onEdit({ kind: 'secret', path, marked: false });
                }}
              >
                {t('integrations.cred.showValue')}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </>
    );
  }
  return (
    <IconAction
      label={t(looksSecret ? 'integrations.cred.markSecretLabel' : 'integrations.cred.notSecretLabel', { name: labelOf(path, t) })}
      hint={looksSecret ? t('integrations.cred.markHintLooks') : t('integrations.cred.markHintVisible')}
      disabled={ctx.disabled}
      onClick={() => ctx.onEdit({ kind: 'secret', path, marked: true })}
    >
      {looksSecret ? <ShieldAlert aria-hidden="true" /> : <LockOpen aria-hidden="true" />}
      {looksSecret ? t('integrations.cred.markSecret') : t('integrations.cred.notSecret')}
    </IconAction>
  );
}

function KeyName({ path, id }: { path: Path; id: string }) {
  const key = path[path.length - 1];
  return typeof key === 'number' ? (
    <span id={id} className="font-mono text-sm text-muted-foreground">
      #{key + 1}
    </span>
  ) : (
    <span id={id} className="break-all font-mono text-sm font-medium">
      {key}
    </span>
  );
}

function RowActions({ ctx, path }: { ctx: Ctx; path: Path }) {
  const t = useT();
  const key = path[path.length - 1];
  return (
    <div className="flex items-center">
      {typeof key === 'string' ? <RenameButton ctx={ctx} path={path} /> : null}
      {typeof key === 'string' ? <MoveButton ctx={ctx} path={path} /> : null}
      {typeof key === 'string' && isContainer(valueAt(ctx.doc, path)) ? (
        <IconAction
          label={t('integrations.cred.duplicateLabel', { name: labelOf(path, t) })}
          hint={t('integrations.cred.duplicate')}
          disabled={ctx.disabled}
          onClick={() => ctx.onEdit({ kind: 'duplicate', path })}
        >
          <CopyPlus aria-hidden="true" />
        </IconAction>
      ) : null}
      <IconAction label={t('integrations.cred.removeLabel', { name: labelOf(path, t) })} hint={t('integrations.cred.remove')} danger disabled={ctx.disabled} onClick={() => ctx.onEdit({ kind: 'remove', path })}>
        <Trash2 aria-hidden="true" />
      </IconAction>
    </div>
  );
}

/** Renaming happens in a small dialog, so the row keeps one layout whatever its type. */
function RenameButton({ ctx, path }: { ctx: Ctx; path: Path }) {
  const t = useT();
  const key = String(path[path.length - 1]);
  const scoped = useScopedId();
  const renameId = scoped(`${slug(pointerOf(path))}-rename`);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(key);
  const edit: Edit = { kind: 'rename', path, to: text };
  const problem = text.trim() === key ? null : editProblem(ctx.doc, edit, t);
  return (
    <>
      <IconAction
        label={t('integrations.cred.renameLabel', { name: labelOf(path, t) })}
        hint={t('integrations.cred.rename')}
        disabled={ctx.disabled}
        onClick={() => {
          setText(key);
          setOpen(true);
        }}
      >
        <Pencil aria-hidden="true" />
      </IconAction>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (problem !== null) return;
              ctx.onEdit(edit);
              setOpen(false);
            }}
          >
            <DialogHeader>
              <DialogTitle>{t('integrations.cred.renameTitle', { name: labelOf(path, t) })}</DialogTitle>
              <DialogDescription>{t('integrations.cred.renameBody')}</DialogDescription>
            </DialogHeader>
            <div className="my-4 space-y-1">
              <Label htmlFor={renameId}>{t('integrations.cred.newName')}</Label>
              <Input
                id={renameId}
                value={text}
                autoFocus
                className="font-mono"
                aria-invalid={problem !== null || undefined}
                onChange={(event) => setText(event.target.value)}
              />
              {problem !== null ? <p role="alert" className="text-xs text-destructive">{problem}</p> : null}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                {t('integrations.cred.cancel')}
              </Button>
              <Button type="submit" disabled={problem !== null}>
                {t('integrations.cred.rename')}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Move a field or group into another group, or to the top of the file. A secret keeps its mark. */
function MoveButton({ ctx, path }: { ctx: Ctx; path: Path }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const targets = open ? moveTargets(ctx.doc, path) : [];
  const [choice, setChoice] = useState('');
  const selected = targets.find((target) => pointerOf(target) === choice) ?? targets[0];
  const scoped = useScopedId();
  const id = scoped(`${slug(pointerOf(path))}-move`);
  return (
    <>
      <IconAction
        label={t('integrations.cred.moveLabel', { name: labelOf(path, t) })}
        hint={t('integrations.cred.moveHint')}
        disabled={ctx.disabled}
        onClick={() => {
          setChoice('');
          setOpen(true);
        }}
      >
        <FolderInput aria-hidden="true" />
      </IconAction>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (selected === undefined) return;
              ctx.onEdit({ kind: 'move', path, into: selected });
              setOpen(false);
            }}
          >
            <DialogHeader>
              <DialogTitle>{t('integrations.cred.moveTitle', { name: labelOf(path, t) })}</DialogTitle>
              <DialogDescription>{t('integrations.cred.moveBody')}</DialogDescription>
            </DialogHeader>
            <div className="my-4 space-y-1">
              <Label htmlFor={id}>{t('integrations.cred.moveInto')}</Label>
              {targets.length > 0 ? (
                <select
                  id={id}
                  className={SELECT_CLASS}
                  value={selected === undefined ? '' : pointerOf(selected)}
                  onChange={(event) => setChoice(event.target.value)}
                >
                  {targets.map((target) => (
                    <option key={pointerOf(target)} value={pointerOf(target)}>
                      {target.length === 0 ? t('integrations.cred.topOfFile') : labelOf(target, t)}
                    </option>
                  ))}
                </select>
              ) : (
                <p role="status" className="text-sm text-muted-foreground">
                  {t('integrations.cred.noTarget')}
                </p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                {t('integrations.cred.cancel')}
              </Button>
              <Button type="submit" disabled={selected === undefined}>
                {t('integrations.cred.move')}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** "Add field" and "Add group" for an object; "Add item" and "Add group" for a list. */
function AddControls({ ctx, parent }: { ctx: Ctx; parent: Path }) {
  const t = useT();
  const [adding, setAdding] = useState<'field' | 'group' | null>(null);
  const [name, setName] = useState('');
  const [value, setValue] = useState('');
  const [secret, setSecret] = useState(false);
  const isList = Array.isArray(valueAt(ctx.doc, parent));
  const scoped = useScopedId();
  const id = scoped(`${slug(pointerOf(parent))}-add`);
  const reset = (): void => {
    setAdding(null);
    setName('');
    setValue('');
    setSecret(false);
  };
  if (adding === null) {
    return (
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={ctx.disabled}
          aria-label={t(isList ? 'integrations.cred.addItemLabel' : 'integrations.cred.addFieldLabel', { name: labelOf(parent, t) })}
          onClick={() => setAdding('field')}
        >
          <Plus aria-hidden="true" />
          {isList ? t('integrations.cred.addItem') : t('integrations.cred.addField')}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={ctx.disabled}
          aria-label={t('integrations.cred.addGroupLabel', { name: labelOf(parent, t) })}
          onClick={() => setAdding('group')}
        >
          <FolderPlus aria-hidden="true" />
          {t('integrations.cred.addGroup')}
        </Button>
      </div>
    );
  }
  const edit: Edit = { kind: 'add', parent, key: isList ? null : name, value: adding === 'group' ? {} : value };
  const problem =
    secret && !isList && adding === 'field' && value !== '' ? (secretValueProblem(value, t) ?? editProblem(ctx.doc, edit, t)) : editProblem(ctx.doc, edit, t);
  return (
    <form
      className="flex flex-wrap items-end gap-2 rounded-md border border-dashed p-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (problem !== null) return;
        if (secret && !isList && adding === 'field' && value !== '') {
          // A typed secret is stored by the CLI, which also marks it (ADR-0053).
          ctx.onEdit({ kind: 'secret-value', path: [...parent, name.trim()], value });
        } else {
          ctx.onEdit(edit);
          if (secret && !isList) ctx.onEdit({ kind: 'secret', path: [...parent, name.trim()], marked: true });
        }
        reset();
      }}
    >
      {!isList ? (
        <div className="space-y-1">
          <Label htmlFor={`${id}-name`} className="text-xs">
            {adding === 'group' ? t('integrations.cred.groupName') : t('integrations.cred.fieldName')}
          </Label>
          <Input id={`${id}-name`} value={name} autoFocus className="h-8 w-44 font-mono" onChange={(event) => setName(event.target.value)} />
        </div>
      ) : null}
      {adding === 'field' ? (
        <div className="min-w-40 flex-1 space-y-1">
          <Label htmlFor={`${id}-value`} className="text-xs">
            {t('integrations.cred.value')}
          </Label>
          <Input
            id={`${id}-value`}
            type={secret ? 'password' : 'text'}
            value={value}
            autoComplete="off"
            spellCheck={false}
            className="h-8 font-mono"
            onChange={(event) => setValue(event.target.value)}
          />
        </div>
      ) : null}
      {adding === 'field' && !isList ? (
        <label className="flex h-8 items-center gap-1.5 text-xs">
          <Checkbox checked={secret} onCheckedChange={(checked) => setSecret(checked === true)} />
          {t('integrations.cred.secret')}
        </label>
      ) : null}
      <Button type="submit" size="sm" disabled={problem !== null || ctx.disabled}>
        {t('integrations.cred.add')}
      </Button>
      <Button type="button" variant="ghost" size="sm" onClick={reset}>
        {t('integrations.cred.cancel')}
      </Button>
      {problem !== null && name !== '' ? (
        <p aria-live="polite" className="w-full text-xs text-destructive">
          {problem}
        </p>
      ) : null}
    </form>
  );
}
