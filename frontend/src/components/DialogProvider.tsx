import { AlertTriangle, CheckCircle2, Info, X, XCircle, type LucideIcon } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import '../dialog.css'

/**
 * One pop-up for the whole app, in place of the browser's window.alert / confirm / prompt.
 *
 *   const dialog = useDialog()
 *   if (await dialog.confirm({ title: 'Remove paper?', message: '…', tone: 'danger', confirmLabel: 'Remove' })) { … }
 *   const reason = await dialog.prompt({ title: 'Reason', label: 'Why?', optional: true })   // string | null
 *   await dialog.alert({ title: 'Could not open PDF', message: error.message, tone: 'error' })
 *
 * The provider is mounted once in main.tsx. Esc or a click outside cancels (alert just closes).
 */

type Tone = 'info' | 'success' | 'warning' | 'error' | 'danger'

type Options = {
  title: string
  message?: ReactNode
  tone?: Tone
  confirmLabel?: string
  cancelLabel?: string
}

type PromptOptions = Options & {
  label?: string
  placeholder?: string
  /** When true an empty answer is allowed. Otherwise the confirm button waits for some text. */
  optional?: boolean
  maxLength?: number
}

type Request =
  | ({ kind: 'alert'; resolve: () => void } & Options)
  | ({ kind: 'confirm'; resolve: (ok: boolean) => void } & Options)
  | ({ kind: 'prompt'; resolve: (value: string | null) => void } & PromptOptions)

type DialogApi = {
  alert: (options: Options) => Promise<void>
  confirm: (options: Options) => Promise<boolean>
  prompt: (options: PromptOptions) => Promise<string | null>
}

const DialogContext = createContext<DialogApi | null>(null)

const TONES: Record<Tone, { icon: LucideIcon; className: string }> = {
  info: { icon: Info, className: 'dlg-info' },
  success: { icon: CheckCircle2, className: 'dlg-success' },
  warning: { icon: AlertTriangle, className: 'dlg-warning' },
  error: { icon: XCircle, className: 'dlg-error' },
  danger: { icon: AlertTriangle, className: 'dlg-error' },
}

export function DialogProvider({ children }: { children: ReactNode }) {
  // Requests wait in a queue so two pop-ups asked for at once show one after the other.
  const [queue, setQueue] = useState<Request[]>([])

  const api = useMemo<DialogApi>(() => {
    const enqueue = (request: Request) => setQueue((current) => [...current, request])
    return {
      alert: (options) => new Promise<void>((resolve) => enqueue({ kind: 'alert', resolve, ...options })),
      confirm: (options) => new Promise<boolean>((resolve) => enqueue({ kind: 'confirm', resolve, ...options })),
      prompt: (options) => new Promise<string | null>((resolve) => enqueue({ kind: 'prompt', resolve, ...options })),
    }
  }, [])

  const current = queue[0]
  const close = useCallback(() => setQueue((items) => items.slice(1)), [])

  return (
    <DialogContext.Provider value={api}>
      {children}
      {current && <DialogView key={queue.length + current.title} request={current} onClose={close} />}
    </DialogContext.Provider>
  )
}

function DialogView({ request, onClose }: { request: Request; onClose: () => void }) {
  const [text, setText] = useState('')
  const confirmRef = useRef<HTMLButtonElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const tone = request.tone ?? (request.kind === 'alert' ? 'info' : 'warning')
  const { icon: Icon, className } = TONES[tone]
  const isPrompt = request.kind === 'prompt'
  const canConfirm = !isPrompt || request.optional || text.trim().length > 0

  const finish = useCallback(
    (ok: boolean) => {
      if (request.kind === 'alert') request.resolve()
      else if (request.kind === 'confirm') request.resolve(ok)
      else request.resolve(ok ? text.trim() : null)
      onClose()
    },
    [request, text, onClose],
  )

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    ;(inputRef.current ?? confirmRef.current)?.focus()
    return () => previous?.focus?.()
  }, [])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') finish(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [finish])

  const confirmLabel = request.confirmLabel ?? (request.kind === 'alert' ? 'OK' : request.tone === 'danger' ? 'Delete' : 'Confirm')

  return (
    <div className="dlg-overlay" onMouseDown={(event) => event.target === event.currentTarget && finish(false)}>
      <section className="dlg-card" role={request.kind === 'alert' ? 'alertdialog' : 'dialog'} aria-modal="true" aria-labelledby="dlg-title" aria-describedby="dlg-message">
        <button type="button" className="dlg-close" onClick={() => finish(false)} aria-label="Close">
          <X size={18} aria-hidden="true" />
        </button>
        <div className={`dlg-icon ${className}`}>
          <Icon size={22} aria-hidden="true" />
        </div>
        <h2 id="dlg-title">{request.title}</h2>
        {request.message && <p id="dlg-message" className="dlg-message">{request.message}</p>}

        {request.kind === 'prompt' && (
          <label className="dlg-field">
            {request.label && <span>{request.label}</span>}
            <textarea
              ref={inputRef}
              rows={3}
              value={text}
              maxLength={request.maxLength ?? 300}
              placeholder={request.placeholder}
              onChange={(event) => setText(event.target.value)}
            />
          </label>
        )}

        <div className="dlg-actions">
          {request.kind !== 'alert' && (
            <button type="button" className="dlg-btn dlg-secondary" onClick={() => finish(false)}>
              {request.cancelLabel ?? 'Cancel'}
            </button>
          )}
          <button
            ref={confirmRef}
            type="button"
            className={`dlg-btn ${tone === 'danger' ? 'dlg-danger' : 'dlg-primary'}`}
            disabled={!canConfirm}
            onClick={() => finish(true)}
          >
            {confirmLabel}
          </button>
        </div>
      </section>
    </div>
  )
}

export function useDialog(): DialogApi {
  const api = useContext(DialogContext)
  if (!api) throw new Error('useDialog must be used inside <DialogProvider>.')
  return api
}
