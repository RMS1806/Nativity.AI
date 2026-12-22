'use client';

import { useState } from 'react';
import { Check, Pencil, X } from 'lucide-react';
import { toast } from 'sonner';
import { errorMessage } from '@/lib/api';
import { cn } from '@/lib/format';

const MAX = 120;

/**
 * A name that can be edited in place: a pencil button, then a text box where
 * Enter saves and Escape cancels. `save` stores the name and returns the name
 * to show afterwards. With `allowEmpty`, an empty name resets to the default.
 */
export function RenameField({ name, save, onRenamed, editing, onEditingChange, allowEmpty = false, label = 'name', className, inputClassName }: {
    name: string;
    save: (name: string) => Promise<string | null>;
    onRenamed: (title: string | null) => void;
    editing: boolean;
    onEditingChange: (editing: boolean) => void;
    allowEmpty?: boolean;
    label?: string;
    className?: string;
    inputClassName?: string;
}) {
    const [draft, setDraft] = useState(name);
    const [saving, setSaving] = useState(false);

    const start = () => { setDraft(name); onEditingChange(true); };

    const submit = async () => {
        const next = draft.trim().replace(/\s+/g, ' ');
        if (next === name) { onEditingChange(false); return; }
        if (!next && !allowEmpty) { toast.error(`Give it a ${label} first.`); return; }
        setSaving(true);
        try {
            onRenamed(await save(next));
            onEditingChange(false);
            toast.success(next ? 'Renamed' : 'Name reset to the file name');
        } catch (err) {
            toast.error(errorMessage(err, 'Could not rename it.'));
        } finally {
            setSaving(false);
        }
    };

    if (!editing) {
        return (
            <button type="button" onClick={start} aria-label={`Rename ${name}`}
                className={cn('grid size-8 shrink-0 place-items-center rounded-[var(--radius-control)] text-ink-3 transition-colors hover:bg-sunken hover:text-ink', className)}>
                <Pencil className="size-4" aria-hidden />
            </button>
        );
    }

    return (
        <form className="flex min-w-0 flex-1 items-center gap-1.5" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
            <input
                autoFocus
                value={draft}
                maxLength={MAX}
                disabled={saving}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); onEditingChange(false); } }}
                onFocus={(e) => e.currentTarget.select()}
                aria-label={label.charAt(0).toUpperCase() + label.slice(1)}
                placeholder={allowEmpty ? 'Leave empty to use the file name' : undefined}
                className={cn('min-w-0 flex-1 rounded-[var(--radius-control)] border border-accent bg-field px-3 text-ink outline-none placeholder:text-ink-4', inputClassName)}
            />
            <button type="submit" disabled={saving} aria-label="Save name"
                className="grid size-9 shrink-0 place-items-center rounded-[var(--radius-control)] bg-primary text-on-primary transition-colors hover:bg-primary-hover disabled:opacity-60">
                <Check className="size-4" aria-hidden />
            </button>
            <button type="button" disabled={saving} onClick={() => onEditingChange(false)} aria-label="Cancel renaming"
                className="grid size-9 shrink-0 place-items-center rounded-[var(--radius-control)] text-ink-3 hover:bg-sunken hover:text-ink">
                <X className="size-4" aria-hidden />
            </button>
        </form>
    );
}
