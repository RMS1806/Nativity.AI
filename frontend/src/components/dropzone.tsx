'use client';

import { useEffect, useMemo, useState } from 'react';
import { Film, UploadCloud, X } from 'lucide-react';
import { cn, formatBytes, formatClock } from '@/lib/format';

export const MAX_UPLOAD_MB = 500;

/** Validate a picked file; returns an error message or null. */
export function checkVideo(file: File): string | null {
    if (!file.type.startsWith('video/')) return 'That file is not a video. Choose an MP4, MOV or WebM file.';
    if (file.size > MAX_UPLOAD_MB * 1024 * 1024) return `That video is ${formatBytes(file.size)}. The limit is ${MAX_UPLOAD_MB} MB.`;
    return null;
}

export function Dropzone({ file, onFile, disabled, progress }: {
    file: File | null;
    onFile: (file: File | null) => void;
    disabled?: boolean;
    progress?: number | null;
}) {
    const [dragging, setDragging] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
    useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
    // Duration belongs to the file it was read from.
    const [meta, setMeta] = useState<{ file: File; duration: number } | null>(null);
    const duration = meta && meta.file === file ? meta.duration : null;

    const pick = (picked: File | undefined) => {
        if (!picked) return;
        const problem = checkVideo(picked);
        setError(problem);
        onFile(problem ? null : picked);
    };

    if (file) {
        const uploading = progress != null;
        return (
            <div className="flex items-center gap-4 rounded-[var(--radius-panel)] border border-line bg-panel p-3">
                <div className="relative aspect-video w-36 shrink-0 overflow-hidden rounded-lg bg-[#0b0b0d]">
                    {preview && (
                        <video
                            src={preview}
                            muted
                            playsInline
                            preload="metadata"
                            onLoadedMetadata={(e) => setMeta({ file, duration: e.currentTarget.duration })}
                            className="size-full object-cover"
                        />
                    )}
                </div>
                <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium">{file.name}</div>
                    <div className="mt-0.5 text-[13px] text-ink-3 tabular">
                        {formatBytes(file.size)}{duration ? ` · ${formatClock(duration)}` : ''}
                    </div>
                    {uploading && (
                        <div className="mt-2.5 flex items-center gap-3">
                            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-sunken" role="progressbar"
                                aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
                                <div className="h-full rounded-full bg-accent transition-[width] duration-300" style={{ width: `${progress}%` }} />
                            </div>
                            <span className="w-10 text-right text-xs text-ink-3 tabular">{progress}%</span>
                        </div>
                    )}
                </div>
                {!uploading && !disabled && (
                    <button type="button" onClick={() => onFile(null)} aria-label="Remove video"
                        className="grid size-9 shrink-0 place-items-center rounded-[var(--radius-control)] text-ink-3 hover:bg-sunken hover:text-ink">
                        <X className="size-4" />
                    </button>
                )}
            </div>
        );
    }

    return (
        <div>
            <label
                onDragOver={(e) => { e.preventDefault(); if (!disabled) setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => { e.preventDefault(); setDragging(false); if (!disabled) pick(e.dataTransfer.files[0]); }}
                className={cn(
                    'flex cursor-pointer flex-col items-center justify-center rounded-[var(--radius-panel)] border border-dashed px-6 py-12 text-center transition-colors duration-150',
                    dragging ? 'border-accent bg-accent-soft' : 'border-line-strong bg-panel hover:border-ink-4 hover:bg-[#fdfdfe]',
                    disabled && 'pointer-events-none opacity-60',
                )}
            >
                <span className="mb-4 grid size-11 place-items-center rounded-full bg-sunken">
                    {dragging ? <Film className="size-5 text-accent-strong" /> : <UploadCloud className="size-5 text-ink-2" />}
                </span>
                <span className="text-[15px] font-medium">Drop your video here, or <span className="text-accent-strong underline">choose a file</span></span>
                <span className="mt-1.5 text-[13px] text-ink-3">MP4, MOV or WebM, up to {MAX_UPLOAD_MB} MB</span>
                <input
                    type="file"
                    accept="video/*"
                    className="sr-only"
                    disabled={disabled}
                    onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ''; }}
                />
            </label>
            {error && <p className="mt-2 text-[13px] text-bad" role="alert">{error}</p>}
        </div>
    );
}
