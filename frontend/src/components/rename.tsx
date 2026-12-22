'use client';

import { useState } from 'react';
import { useAuth } from '@clerk/nextjs';
import { Check, Pencil, X } from 'lucide-react';
import { toast } from 'sonner';
import { errorMessage, renameProject } from '@/lib/api';
import { cn } from '@/lib/format';

const MAX = 120;

/**
 * A project name that can be edited in place. Enter saves, Escape cancels,
 * an empty name goes back to the file name.
 */
export function RenameField({ jobId, name, onRenamed, className, inputClassName, editing, onEditingChange }: {
    jobId: string;
    name: string;
    onRenamed: (title: string | null) => void;
    className?: string;
    inputClassName?: string;
    editing: boolean;
    onEditingChange: (editing: boolean) => void;
}) {
    const { getToken } = useAuth();
    const [draft, setDraft] = useState(name);
    const [saving, setSaving] = useState(false);

    const start = () => { setDraft(name); onEditingChange(true); };

    const save = async () => {
        const next = draft.trim().replace(/\s+/g, ' ');
        if (next === name) { onEditingChange(false); return; }
        setSaving(true);
        try {
            const { title } = await renameProject(jobId, next, getToken);
            onRenamed(title);
            onEditingChange(false);
            toast.success(next ? 'Project renamed' : 'Name reset to the file name');
        } catch (err) {
            toast.error(errorMessage(err, 'Could not rename the project.'));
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
        <form
            className="flex min-w-0 flex-1 items-center gap-1.5"
            onSubmit={(e) => { e.preventDefault(); void save(); }}
        >
            <input
                autoFocus
                value={draft}
                maxLength={MAX}
                disabled={saving}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); onEditingChange(false); } }}
                onFocus={(e) => e.currentTarget.select()}
                aria-label="Project name"
                placeholder="Leave empty to use the file name"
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
