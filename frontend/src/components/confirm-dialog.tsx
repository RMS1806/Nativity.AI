'use client';

import { useEffect, useRef } from 'react';
import { Button } from '@/components/ui';

/* ── Confirm dialog (native <dialog>: focus trap and Escape for free) ── */

export function ConfirmDialog({ open, title, body, confirmLabel, busy, onConfirm, onClose }: {
    open: boolean; title: string; body: React.ReactNode; confirmLabel: string; busy?: boolean;
    onConfirm: () => void; onClose: () => void;
}) {
    const ref = useRef<HTMLDialogElement>(null);
    useEffect(() => {
        const dialog = ref.current;
        if (!dialog) return;
        if (open && !dialog.open) dialog.showModal();
        if (!open && dialog.open) dialog.close();
    }, [open]);

    return (
        <dialog
            ref={ref}
            onClose={onClose}
            onClick={(e) => { if (e.target === ref.current) onClose(); }}
            className="m-auto w-[min(420px,calc(100vw-32px))] rounded-[14px] border border-line bg-panel p-0 text-ink shadow-[var(--shadow-overlay)] backdrop:bg-[rgb(17_17_20/0.35)]"
        >
            <div className="p-6">
                <h2 className="text-[17px] font-semibold">{title}</h2>
                <div className="mt-2 text-sm leading-relaxed text-ink-3">{body}</div>
                <div className="mt-6 flex justify-end gap-2">
                    <Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>
                    <Button variant="danger" onClick={onConfirm} loading={busy}>{confirmLabel}</Button>
                </div>
            </div>
        </dialog>
    );
}
