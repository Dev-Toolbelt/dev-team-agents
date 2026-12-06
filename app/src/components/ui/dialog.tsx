import * as React from "react"
import { XIcon } from "lucide-react"
import { cn } from "@/lib/utils"
import { useT } from "../../renderer/i18n/LanguageProvider.js"
import { Dialog as DialogPrimitive } from "radix-ui"

/**
 * No enter/exit animation. `tw-animate-css` — the utility shadcn/ui normally pulls in for
 * this — is deliberately not a dependency of this project yet; Radix's own open/close
 * behaviour (mount on open, unmount on close) is correct and legible without it.
 */

const TABBABLE =
  'a[href],button:not([disabled]),input:not([disabled]):not([type="hidden"]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'

/**
 * Whether a focus candidate is actually reachable. `[hidden]` / `aria-hidden` subtrees are excluded by
 * markup. For layout, `checkVisibility()` is used when the engine has it (it also covers
 * `visibility: hidden`). Otherwise a zero-box probe is used, but only when the dialog root itself
 * has boxes: a root with none means there is no layout engine (jsdom) or nothing is rendered yet, and
 * "no boxes" then says nothing about the candidate, so it counts as visible and tests exercise the real path.
 */
function isReachable(element: HTMLElement, root: HTMLElement) {
  if (element.closest('[hidden], [aria-hidden="true"]')) return false
  if (typeof element.checkVisibility === "function") {
    return element.checkVisibility({ visibilityProperty: true })
  }
  if (root.getClientRects().length === 0) return true
  return element.getClientRects().length > 0
}

function Dialog({ ...props }: React.ComponentProps<typeof DialogPrimitive.Root>) {
  return <DialogPrimitive.Root data-slot="dialog" {...props} />
}

function DialogTrigger({
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Trigger>) {
  return <DialogPrimitive.Trigger data-slot="dialog-trigger" {...props} />
}

function DialogPortal({
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Portal>) {
  return <DialogPrimitive.Portal data-slot="dialog-portal" {...props} />
}

function DialogClose({ ...props }: React.ComponentProps<typeof DialogPrimitive.Close>) {
  return <DialogPrimitive.Close data-slot="dialog-close" {...props} />
}

function DialogOverlay({
  className,
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Overlay>) {
  return (
    <DialogPrimitive.Overlay
      data-slot="dialog-overlay"
      className={cn("fixed inset-0 z-50 bg-black/50", className)}
      {...props}
    />
  )
}

function DialogContent({
  className,
  children,
  showCloseButton = true,
  onOpenAutoFocus,
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Content> & {
  showCloseButton?: boolean
}) {
  const t = useT()
  return (
    <DialogPortal data-slot="dialog-portal">
      <DialogOverlay />
      <DialogPrimitive.Content
        data-slot="dialog-content"
        onOpenAutoFocus={(event) => {
          onOpenAutoFocus?.(event)
          if (event.defaultPrevented) return
          // `DialogBody` is focusable so a keyboard can scroll it, but it must never be where focus
          // lands on open: go to the first other tabbable element, as Radix did before the body had a tab stop.
          const root = event.currentTarget as HTMLElement | null
          if (!root) return
          const target = Array.from(root.querySelectorAll<HTMLElement>(TABBABLE)).find(
            (element) => element.getAttribute("data-slot") !== "dialog-body" && isReachable(element, root)
          )
          event.preventDefault()
          target?.focus()
          if (!target || document.activeElement !== target) root.focus()
        }}
        className={cn(
          "fixed top-[50%] left-[50%] z-50 flex max-h-[calc(100dvh-2rem)] w-full max-w-[calc(100%-2rem)] translate-x-[-50%] translate-y-[-50%] flex-col gap-4 overflow-y-auto rounded-lg border bg-background p-6 shadow-lg sm:max-w-lg",
          className
        )}
        {...props}
      >
        {children}
        {showCloseButton ? (
          <DialogPrimitive.Close
            data-slot="dialog-close"
            className="absolute top-4 right-4 rounded-xs opacity-70 outline-none transition-opacity hover:opacity-100 focus:ring-[3px] focus:ring-ring/50 disabled:pointer-events-none [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4"
          >
            <XIcon />
            <span className="sr-only">{t('shell.dialog.close')}</span>
          </DialogPrimitive.Close>
        ) : null}
      </DialogPrimitive.Content>
    </DialogPortal>
  )
}

function DialogHeader({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dialog-header"
      className={cn("flex flex-col gap-2 text-center sm:text-left", className)}
      {...props}
    />
  )
}

/**
 * The part of a dialog that scrolls. `DialogContent` is capped at the window's height (and
 * scrolls as a whole when it has no body); with a body, the header and footer stay put and
 * only this scrolls, so a long form never pushes its own confirm button off-screen. The
 * negative margin keeps the scrollbar at the dialog's edge instead of against the fields.
 * It is a focusable, named region so a keyboard can scroll it when it holds nothing focusable; it is
 * named after the dialog's title unless `aria-label` / `aria-labelledby` is passed; with no
 * name available it keeps the tab stop but drops the `region` role. A caller's `tabIndex` / `role`
 * props override these defaults.
 */
function DialogBody({ className, ...props }: React.ComponentProps<"div">) {
  const ref = React.useRef<HTMLDivElement>(null)
  const [titleId, setTitleId] = React.useState<string>()
  React.useEffect(() => {
    const dialog = ref.current?.closest('[role="dialog"]')
    if (!dialog) return
    // Radix sets the dialog's `aria-labelledby` once its title registers, which can be after this mounts.
    const read = () => setTitleId(dialog.getAttribute("aria-labelledby") ?? undefined)
    read()
    const observer = new MutationObserver(read)
    observer.observe(dialog, { attributes: true, attributeFilter: ["aria-labelledby"] })
    return () => observer.disconnect()
  }, [])
  const named = props["aria-label"] !== undefined || props["aria-labelledby"] !== undefined
  const hasName = named || titleId !== undefined
  return (
    <div
      ref={ref}
      data-slot="dialog-body"
      role={hasName ? "region" : undefined}
      tabIndex={0}
      aria-labelledby={named ? undefined : titleId}
      className={cn(
        "-mx-6 min-h-0 flex-1 overflow-y-auto px-6 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50",
        className
      )}
      {...props}
    />
  )
}

function DialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dialog-footer"
      className={cn(
        "flex flex-col-reverse gap-2 sm:flex-row sm:justify-end",
        className
      )}
      {...props}
    />
  )
}

function DialogTitle({
  className,
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Title>) {
  return (
    <DialogPrimitive.Title
      data-slot="dialog-title"
      className={cn("text-lg leading-none font-semibold", className)}
      {...props}
    />
  )
}

function DialogDescription({
  className,
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Description>) {
  return (
    <DialogPrimitive.Description
      data-slot="dialog-description"
      className={cn("text-sm text-muted-foreground", className)}
      {...props}
    />
  )
}

export {
  Dialog,
  DialogBody,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogOverlay,
  DialogPortal,
  DialogTitle,
  DialogTrigger,
}
