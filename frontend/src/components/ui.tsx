import Link from 'next/link';
import { forwardRef } from 'react';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/format';
import type { JobStatus } from '@/types';

/* ── Buttons ──────────────────────────────────────────────────────────── */

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';
type Size = 'sm' | 'md' | 'lg';

const base =
    'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-[var(--radius-control)] font-medium ' +
    'transition-[background-color,border-color,color,transform] duration-150 ease-[var(--ease-out)] ' +
    'active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50 select-none';

const variants: Record<Variant, string> = {
    primary: 'bg-primary text-on-primary hover:bg-primary-hover',
    secondary: 'bg-panel text-ink border border-line-strong hover:bg-sunken hover:border-ink-4',
    ghost: 'text-ink-2 hover:bg-sunken hover:text-ink',
    danger: 'bg-danger text-on-danger hover:bg-danger-hover',
};

const sizes: Record<Size, string> = {
    sm: 'h-8 px-3 text-[13px]',
    md: 'h-10 px-4 text-sm',
    lg: 'h-12 px-5 text-[15px]',
};

export function buttonClass(variant: Variant = 'primary', size: Size = 'md', extra?: string) {
    return cn(base, variants[variant], sizes[size], extra);
}

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
    variant?: Variant;
    size?: Size;
    loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
    { variant = 'primary', size = 'md', loading, className, children, disabled, ...props }, ref,
) {
    return (
        <button ref={ref} className={buttonClass(variant, size, className)} disabled={disabled || loading} {...props}>
            {loading && <Loader2 className="size-4 animate-spin" aria-hidden />}
            {children}
        </button>
    );
});

export function LinkButton({ href, variant = 'primary', size = 'md', className, children, ...props }:
    { href: string; variant?: Variant; size?: Size; className?: string; children: React.ReactNode } &
    Omit<React.AnchorHTMLAttributes<HTMLAnchorElement>, 'href'>) {
    const external = href.startsWith('http');
    if (external) {
        return <a href={href} className={buttonClass(variant, size, className)} {...props}>{children}</a>;
    }
    return <Link href={href} className={buttonClass(variant, size, className)} {...props}>{children}</Link>;
}

/* ── Status ───────────────────────────────────────────────────────────── */

const statusLook: Record<JobStatus, { label: string; cls: string; dot: string }> = {
    pending: { label: 'Queued', cls: 'bg-sunken text-ink-2', dot: 'bg-ink-4' },
    analyzing: { label: 'Processing', cls: 'bg-accent-soft text-accent-strong', dot: 'bg-accent animate-pulse' },
    generating_audio: { label: 'Processing', cls: 'bg-accent-soft text-accent-strong', dot: 'bg-accent animate-pulse' },
    stitching: { label: 'Processing', cls: 'bg-accent-soft text-accent-strong', dot: 'bg-accent animate-pulse' },
    complete: { label: 'Ready', cls: 'bg-ok-soft text-ok', dot: 'bg-ok' },
    failed: { label: 'Failed', cls: 'bg-bad-soft text-bad', dot: 'bg-bad' },
};

export function StatusBadge({ status }: { status: JobStatus }) {
    const look = statusLook[status] ?? statusLook.pending;
    return (
        <span className={cn('inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium', look.cls)}>
            <span className={cn('size-1.5 rounded-full', look.dot)} aria-hidden />
            {look.label}
        </span>
    );
}

export function Spinner({ className }: { className?: string }) {
    return <Loader2 className={cn('size-4 animate-spin text-ink-3', className)} aria-hidden />;
}

/* ── Layout pieces ────────────────────────────────────────────────────── */

export function Panel({ className, children, ...props }: React.HTMLAttributes<HTMLDivElement>) {
    return (
        <div className={cn('rounded-[var(--radius-panel)] border border-line bg-panel', className)} {...props}>
            {children}
        </div>
    );
}

export function PageHeader({ title, description, actions }:
    { title: string; description?: React.ReactNode; actions?: React.ReactNode }) {
    return (
        <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <div className="min-w-0">
                <h1 className="text-[26px] font-semibold leading-tight tracking-[-0.025em]">{title}</h1>
                {description && <p className="mt-1.5 text-[15px] text-ink-3">{description}</p>}
            </div>
            {actions && <div className="flex shrink-0 gap-2">{actions}</div>}
        </div>
    );
}

export function Skeleton({ className }: { className?: string }) {
    return <div className={cn('animate-pulse rounded-md bg-sunken', className)} aria-hidden />;
}

export function Logo({ className }: { className?: string }) {
    return (
        <span className={cn('inline-flex items-center gap-2 font-semibold tracking-[-0.02em] text-ink', className)}>
            <svg viewBox="0 0 24 24" className="size-6" aria-hidden>
                <rect width="24" height="24" rx="6" fill="#f0b9a6" />
                <path d="M7 16.5V7.5l10 9v-9" stroke="#2a1418" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" fill="none" />
                <circle cx="17" cy="16.5" r="1.6" fill="#2a1418" />
            </svg>
            <span className="text-[17px]">Nativity<span className="text-ink-3">.ai</span></span>
        </span>
    );
}
