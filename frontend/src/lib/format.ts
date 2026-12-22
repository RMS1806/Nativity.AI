/** Last path segment of a storage key, without the upload prefix. */
export function fileName(key?: string | null): string {
    if (!key) return 'Untitled video';
    return decodeURIComponent(key.split('/').pop() || key);
}

export function formatSize(mb?: number | null): string {
    if (mb == null) return '';
    return mb >= 1000 ? `${(mb / 1024).toFixed(1)} GB` : mb >= 10 ? `${Math.round(mb)} MB` : `${mb.toFixed(1)} MB`;
}

export function formatBytes(bytes: number): string {
    return formatSize(bytes / (1024 * 1024));
}

/** "Just now", "12 min ago", "3 h ago", "Yesterday", "4 Sep". */
export function formatWhen(iso?: string | null, now: Date = new Date()): string {
    if (!iso) return '';
    const then = new Date(iso);
    if (Number.isNaN(then.getTime())) return '';
    const mins = Math.round((now.getTime() - then.getTime()) / 60000);
    if (mins < 1) return 'Just now';
    if (mins < 60) return `${mins} min ago`;
    const hours = Math.round(mins / 60);
    if (hours < 24) return `${hours} h ago`;
    if (hours < 48) return 'Yesterday';
    return then.toLocaleDateString('en-IN', {
        day: 'numeric', month: 'short', ...(then.getFullYear() !== now.getFullYear() ? { year: 'numeric' } : {}),
    });
}

/** Seconds -> "1:05" or "1:02:03". */
export function formatClock(seconds: number): string {
    const s = Math.max(0, Math.round(seconds));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = String(s % 60).padStart(2, '0');
    return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

export function cn(...parts: Array<string | false | null | undefined>): string {
    return parts.filter(Boolean).join(' ');
}
