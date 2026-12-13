import { useId } from 'react'
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
} from 'react'

/** Class-name join that drops falsy branches, so conditionals stay inline. */
export function cx(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(' ')
}

// ── Panel: the lit white surface the whole design sits on ───────────────────

export function Panel({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  return (
    <div
      className={cx(
        // `body` is the dark stage, so its colour is white. A light surface
        // that does not restate its own colour hands white text to every node
        // inside it that never set one — which is how the call timer went
        // missing: white on white, present in the DOM, invisible on screen.
        'rounded-2xl border border-[#d3e9e9] bg-white text-[#08383a]',
        'shadow-[0_1px_2px_rgba(8,56,58,0.05)]',
        className,
      )}
    >
      {children}
    </div>
  )
}

export function PanelHeader({
  title,
  hint,
  action,
}: {
  title: ReactNode
  hint?: ReactNode
  action?: ReactNode
}) {
  return (
    <header className="flex items-start justify-between gap-3 border-b border-[#e3f2f2] px-4 py-3">
      <div className="min-w-0">
        <h2 className="text-[0.98rem] font-extrabold tracking-tight text-[#08383a]">{title}</h2>
        {hint ? <p className="mt-0.5 text-[0.78rem] text-[#456669]">{hint}</p> : null}
      </div>
      {action ? <div className="flex-none">{action}</div> : null}
    </header>
  )
}

// ── Chip ────────────────────────────────────────────────────────────────────

export type Tone = 'neutral' | 'brand' | 'ok' | 'warn' | 'danger'

const CHIP_TONE: Record<Tone, string> = {
  neutral: 'bg-[#f2fbfb] border-[#d3e9e9] text-[#456669]',
  brand: 'bg-[#e4f8f8] border-[#a8ecec] text-[#186a6a]',
  ok: 'bg-[#e2f4ea] border-[#a3e4c4] text-[#106b45]',
  warn: 'bg-[#fdf1df] border-[#f3d9a8] text-[#9c5a00]',
  danger: 'bg-[#fdeceb] border-[#f6c9c5] text-[#c0332a]',
}

export function Chip({
  tone = 'neutral',
  children,
  className = '',
  title,
}: {
  tone?: Tone
  children: ReactNode
  className?: string
  title?: string
}) {
  return (
    <span
      title={title}
      className={cx(
        'inline-flex items-center gap-1 rounded-full border px-3 py-1 text-[0.75rem] font-bold whitespace-nowrap',
        CHIP_TONE[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

// ── Button ──────────────────────────────────────────────────────────────────

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'warn' | 'success'

/*
 * One variant per look, and callers pick one — they do not pass a background
 * through `className`.
 *
 * Tailwind emits utilities in its own order, not the order they appear in a
 * class string, so `cx(BUTTON_VARIANT.secondary, 'bg-[#106b45]')` is a coin
 * toss over which background wins. The listening microphone lost that toss and
 * rendered as a washed-out grey pill.
 */
const BUTTON_VARIANT: Record<Variant, string> = {
  primary: 'bg-[#08383a] text-white hover:bg-[#1f7e7e] border border-transparent',
  success: 'bg-[#106b45] text-white hover:bg-[#0c5336] border border-transparent',
  secondary: 'bg-[#f2fbfb] text-[#186a6a] border border-[#d3e9e9] hover:bg-[#e4f8f8]',
  ghost: 'bg-transparent text-[#186a6a] border border-transparent hover:bg-[#f2fbfb]',
  danger: 'bg-[#fef2f2] text-[#a82a22] border border-[#fecaca] hover:bg-[#fee2e2]',
  warn: 'bg-[#fffdf0] text-[#b45309] border border-[#ffe082] hover:bg-[#fff9c4]',
}

interface BtnProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
}

export function Btn({ variant = 'secondary', className = '', ...rest }: BtnProps) {
  return (
    <button
      {...rest}
      className={cx(
        'inline-flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-[0.84rem] font-extrabold transition-all',
        'cursor-pointer active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-45 disabled:active:scale-100',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1f7e7e]',
        BUTTON_VARIANT[variant],
        className,
      )}
    />
  )
}

// ── Stat tile ───────────────────────────────────────────────────────────────

export function StatTile({
  value,
  label,
  sub,
  className = '',
}: {
  value: ReactNode
  label: ReactNode
  sub?: ReactNode
  className?: string
}) {
  return (
    <div className={cx('rounded-xl border border-[#d3e9e9] bg-white p-3', className)}>
      <p className="font-mono text-[1.4rem] leading-none font-extrabold text-[#08383a]">{value}</p>
      <p className="mt-1.5 text-[0.78rem] font-bold text-[#3d6265]">{label}</p>
      {sub ? <p className="mt-0.5 text-[0.72rem] text-[#456669]">{sub}</p> : null}
    </div>
  )
}

// ── Small pieces ────────────────────────────────────────────────────────────

/** Blinking dot plus label. Used for "live" and "in call" indicators. */
export function LiveDot({ label, tone = 'ok' }: { label: ReactNode; tone?: 'ok' | 'danger' }) {
  return (
    <span className="inline-flex items-center gap-2 text-[0.82rem] font-semibold">
      <span
        className={cx(
          'animate-bl inline-block h-2.5 w-2.5 rounded-full',
          tone === 'ok' ? 'bg-[#106b45]' : 'bg-[#e2564c]',
        )}
      />
      {label}
    </span>
  )
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-[#b9dcdc] bg-[#f8fdfd] p-6 text-center">
      <p className="text-[0.92rem] font-extrabold text-[#08383a]">{title}</p>
      {children ? <div className="mt-1 text-[0.82rem] text-[#456669]">{children}</div> : null}
    </div>
  )
}

export function Alert({
  tone = 'warn',
  title,
  children,
  action,
}: {
  tone?: Tone
  title?: ReactNode
  children: ReactNode
  action?: ReactNode
}) {
  return (
    <div
      role="status"
      className={cx(
        'flex items-start justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-[0.84rem]',
        CHIP_TONE[tone],
      )}
    >
      <div className="min-w-0">
        {title ? <p className="font-extrabold">{title}</p> : null}
        <div className={title ? 'mt-0.5' : ''}>{children}</div>
      </div>
      {action ? <div className="flex-none">{action}</div> : null}
    </div>
  )
}

/** Label/value row for the read-only receipts this design leans on. */
export function DataRow({ label, value }: { label: ReactNode; value: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-[#eef7f7] py-1.5 last:border-b-0">
      <span className="text-[0.8rem] font-medium text-[#456669]">{label}</span>
      <span className="text-right text-[0.86rem] font-bold text-[#08383a]">{value}</span>
    </div>
  )
}

// ── Form field ──────────────────────────────────────────────────────────────

interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  hint?: ReactNode
  error?: string
}

export function Field({ label, hint, error, className, id, ...rest }: FieldProps) {
  const generated = useId()
  const inputId = id ?? generated
  const describedBy = hint || error ? `${inputId}-note` : undefined

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="text-[0.82rem] font-bold text-[#08383a]">
        {label}
      </label>
      <input
        {...rest}
        id={inputId}
        aria-describedby={describedBy}
        aria-invalid={error ? true : undefined}
        className={cx(
          'rounded-xl border bg-[#f8fdfd] px-3 py-2.5 text-[0.92rem] font-medium text-[#08383a]',
          'outline-none transition-colors placeholder:text-[#456669]',
          error ? 'border-[#c0332a]' : 'border-[#b9dcdc] focus:border-[#1f7e7e]',
          className,
        )}
      />
      {(hint || error) && (
        <p
          id={describedBy}
          className={cx('text-[0.76rem]', error ? 'font-semibold text-[#c0332a]' : 'text-[#456669]')}
        >
          {error ?? hint}
        </p>
      )}
    </div>
  )
}

interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string
  hint?: ReactNode
}

export function SelectField({ label, hint, id, children, className, ...rest }: SelectFieldProps) {
  const generated = useId()
  const selectId = id ?? generated
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={selectId} className="text-[0.82rem] font-bold text-[#08383a]">
        {label}
      </label>
      <select
        {...rest}
        id={selectId}
        className={cx(
          'cursor-pointer rounded-xl border border-[#b9dcdc] bg-[#f8fdfd] px-3 py-2.5',
          'text-[0.92rem] font-medium text-[#08383a] outline-none focus:border-[#1f7e7e]',
          className,
        )}
      >
        {children}
      </select>
      {hint && <p className="text-[0.76rem] text-[#456669]">{hint}</p>}
    </div>
  )
}

/**
 * A checkbox with its statement beside it.
 *
 * Used for the one place an operator asserts something the system cannot
 * observe: that they read an address back and the customer agreed. The claim
 * is deliberately written out in full rather than abbreviated to a label.
 */
export function CheckStatement({
  checked,
  disabled,
  onChange,
  children,
}: {
  checked: boolean
  disabled?: boolean
  onChange: (checked: boolean) => void
  children: ReactNode
}) {
  return (
    <label
      className={cx(
        'flex items-start gap-3 rounded-xl border px-3.5 py-2.5 text-[0.86rem]',
        disabled
          ? 'border-[#e3f2f2] bg-[#f8fdfd] opacity-60'
          : 'cursor-pointer border-[#b9dcdc] bg-white hover:bg-[#f8fdfd]',
      )}
    >
      <input
        type="checkbox"
        className="mt-0.5 h-4.5 w-4.5 flex-none accent-[#1f7e7e]"
        disabled={disabled}
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span className="text-[#08383a]">{children}</span>
    </label>
  )
}
