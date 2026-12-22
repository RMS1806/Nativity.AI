'use client';

import { useRef, useState } from 'react';
import { Check, Copy, Download, Plus } from 'lucide-react';
import { toast } from 'sonner';
import { Button, Panel, Spinner } from '@/components/ui';
import { cn } from '@/lib/format';
import { SOURCE_LANGUAGES, languageName } from '@/lib/languages';
import type { CulturalInsight, CulturalReport, JobStatus, Segment, YouTubeMetadata } from '@/types';

/* ── Progress ─────────────────────────────────────────────────────────── */

const STEPS: { status: JobStatus[]; label: string; detail: string }[] = [
    { status: ['pending'], label: 'Queued', detail: 'Waiting for the previous video to finish' },
    { status: ['analyzing'], label: 'Understanding the speech', detail: 'Transcribing and adapting each line' },
    { status: ['generating_audio'], label: 'Recording the new voice', detail: 'Voicing every line in the new language' },
    { status: ['stitching'], label: 'Mixing', detail: 'Fitting each line to the speaker and mixing over the original' },
];

export function JobProgress({ status, progress, message }: { status: JobStatus; progress: number; message: string }) {
    const current = Math.max(0, STEPS.findIndex((s) => s.status.includes(status)));
    return (
        <Panel className="p-6 sm:p-8">
            <div className="flex items-baseline justify-between gap-4">
                <h2 className="text-[17px] font-semibold">Dubbing your video</h2>
                <span className="text-sm text-ink-3 tabular">{progress}%</span>
            </div>
            <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-valuenow={progress}
                aria-valuemin={0} aria-valuemax={100} aria-label="Dubbing progress">
                <div className="h-full rounded-full bg-accent transition-[width] duration-700 ease-[var(--ease-out)]" style={{ width: `${Math.max(progress, 3)}%` }} />
            </div>
            <ol className="mt-7 space-y-4">
                {STEPS.map((step, i) => {
                    const done = i < current;
                    const active = i === current;
                    return (
                        <li key={step.label} className="flex gap-3">
                            <span className={cn('mt-0.5 grid size-5 shrink-0 place-items-center rounded-full',
                                done ? 'bg-primary text-on-primary' : active ? 'bg-accent-soft' : 'bg-sunken')}>
                                {done ? <Check className="size-3" strokeWidth={3} aria-hidden /> : active ? <Spinner className="size-3 text-accent-strong" /> : null}
                            </span>
                            <div>
                                <div className={cn('text-sm', active ? 'font-medium text-ink' : done ? 'text-ink-2' : 'text-ink-4')}>{step.label}</div>
                                {active && <div className="mt-0.5 text-[13px] text-ink-3">{message || step.detail}</div>}
                            </div>
                        </li>
                    );
                })}
            </ol>
            <p className="mt-8 border-t border-line pt-5 text-[13px] text-ink-3">
                Most videos take 1 to 5 minutes. You can leave this page; the dub keeps going and appears in Projects.
            </p>
        </Panel>
    );
}

/* ── Player with Dubbed / Original switch ─────────────────────────────── */

export function ComparePlayer({ dubbedUrl, originalUrl }: { dubbedUrl: string; originalUrl?: string | null }) {
    const ref = useRef<HTMLVideoElement>(null);
    const [showOriginal, setShowOriginal] = useState(false);

    const switchTo = (original: boolean) => {
        const video = ref.current;
        if (!video || original === showOriginal) return;
        const time = video.currentTime;
        const playing = !video.paused;
        setShowOriginal(original);
        const resume = () => {
            video.currentTime = time;
            if (playing) void video.play().catch(() => { });
            video.removeEventListener('loadedmetadata', resume);
        };
        video.addEventListener('loadedmetadata', resume);
    };

    return (
        <div>
            <div className="overflow-hidden rounded-[var(--radius-panel)] bg-screen">
                <video ref={ref} key="player" src={showOriginal && originalUrl ? originalUrl : dubbedUrl} controls playsInline
                    preload="metadata" className="aspect-video w-full" />
            </div>
            {originalUrl && (
                <div className="mt-3 inline-flex rounded-[var(--radius-control)] bg-sunken p-1" role="group" aria-label="Audio version">
                    {[false, true].map((original) => (
                        <button key={String(original)} type="button" onClick={() => switchTo(original)} aria-pressed={showOriginal === original}
                            className={cn('h-8 rounded-md px-3.5 text-[13px] transition-colors duration-150',
                                showOriginal === original ? 'bg-panel font-medium text-ink shadow-[0_1px_3px_rgb(0_0_0/0.35)]' : 'text-ink-3 hover:text-ink')}>
                            {original ? 'Original' : 'Dubbed'}
                        </button>
                    ))}
                </div>
            )}
        </div>
    );
}

/* ── Downloads ────────────────────────────────────────────────────────── */

export function DownloadRow({ title, detail, href, onClick }: { title: string; detail: string; href?: string | null; onClick?: () => void }) {
    const content = (
        <>
            <span className="min-w-0">
                <span className="block text-sm font-medium">{title}</span>
                <span className="block truncate text-[13px] text-ink-3">{detail}</span>
            </span>
            <span className="grid size-8 shrink-0 place-items-center rounded-[var(--radius-control)] border border-line text-ink-2 transition-colors group-hover:border-line-strong group-hover:bg-sunken group-hover:text-ink">
                <Download className="size-4" aria-hidden />
            </span>
        </>
    );
    const cls = 'group flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors duration-150 hover:bg-hover';
    if (href) return <a href={href} target="_blank" rel="noopener" download className={cls} aria-label={`Download ${title}`}>{content}</a>;
    return <button type="button" onClick={onClick} className={cls} aria-label={`Download ${title}`}>{content}</button>;
}

/** A row that makes a file on request: a plus to start, a spinner while it is being made. */
export function MakeRow({ title, detail, busy, onClick }: { title: string; detail: string; busy: boolean; onClick: () => void }) {
    return (
        <button
            type="button"
            onClick={onClick}
            disabled={busy}
            className="group flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors duration-150 enabled:hover:bg-hover disabled:cursor-default"
            aria-label={busy ? `${title}: being made` : `Make ${title}`}
        >
            <span className="min-w-0">
                <span className="block text-sm font-medium">{title}</span>
                <span className="block text-[13px] text-ink-3" aria-live="polite">{detail}</span>
            </span>
            <span className="grid size-8 shrink-0 place-items-center rounded-[var(--radius-control)] border border-line text-ink-2 transition-colors group-enabled:group-hover:border-line-strong group-enabled:group-hover:bg-sunken group-enabled:group-hover:text-ink">
                {busy ? <Spinner /> : <Plus className="size-4" aria-hidden />}
            </span>
        </button>
    );
}

/* ── Script ───────────────────────────────────────────────────────────── */

function clock(t: string) {
    const parts = String(t).split(':').map(Number);
    const s = parts.length === 3 ? parts[0] * 3600 + parts[1] * 60 + parts[2] : parts.length === 2 ? parts[0] * 60 + parts[1] : parts[0];
    const m = Math.floor(s / 60);
    return `${m}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
}

export function Script({ segments }: { segments: Segment[] }) {
    if (!segments.length) return <p className="py-8 text-center text-sm text-ink-3">No script for this project.</p>;
    return (
        <ol className="divide-y divide-line">
            {segments.map((seg, i) => (
                <li key={i} className="grid gap-x-6 gap-y-1 py-4 sm:grid-cols-[56px_1fr_1fr]">
                    <span className="font-mono text-xs text-ink-4 tabular sm:pt-0.5">{clock(seg.start_time)}</span>
                    <p className="text-sm leading-relaxed text-ink-3">{seg.original_text}</p>
                    <p className="text-[15px] leading-relaxed text-ink">{seg.translated_text}</p>
                </li>
            ))}
        </ol>
    );
}

/* ── Script review ────────────────────────────────────────────────────── */

/** The draft script, editable line by line, before anything is voiced. */
export function ScriptReview({ segments, rtl, heard, unsure, onApprove, onReanalyze }: {
    segments: Segment[];
    rtl?: boolean;
    /** The language Gemini heard, and whether it was unsure of it. */
    heard?: string | null;
    unsure?: boolean;
    onApprove: (lines: { index: number; translated_text: string }[]) => Promise<void>;
    onReanalyze: (sourceLanguage: string) => Promise<void>;
}) {
    const [texts, setTexts] = useState(() => segments.map((s) => s.translated_text ?? ''));
    const [busy, setBusy] = useState(false);
    const [spoken, setSpoken] = useState(SOURCE_LANGUAGES.some((l) => l.code === heard) ? heard! : 'english');
    const changed = texts.map((t, i) => t.trim() !== (segments[i].translated_text ?? '').trim());
    const edits = changed.filter(Boolean).length;

    const approve = async () => {
        setBusy(true);
        try {
            await onApprove(texts.map((t, i) => ({ index: i, translated_text: t })).filter((_, i) => changed[i]));
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="max-w-4xl">
            {unsure && (
                <Panel className="mb-4 border-accent/50 p-5">
                    <h2 className="text-[15px] font-semibold">Is the video in {languageName(heard) || 'this language'}?</h2>
                    <p className="mt-1 text-sm leading-relaxed text-ink-3">
                        We were not sure which language is spoken. If the original lines below look wrong, choose the right language and we will listen again.
                    </p>
                    <div className="mt-4 flex flex-wrap items-center gap-2">
                        <select value={spoken} onChange={(e) => setSpoken(e.target.value)} disabled={busy} aria-label="Language spoken in the video"
                            className="h-9 rounded-[var(--radius-control)] border border-line bg-field px-3 text-sm text-ink outline-none hover:border-line-strong focus:border-accent">
                            {SOURCE_LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
                        </select>
                        <Button variant="secondary" size="sm" loading={busy} disabled={spoken === heard}
                            onClick={async () => { setBusy(true); try { await onReanalyze(spoken); } finally { setBusy(false); } }}>
                            Listen again
                        </Button>
                    </div>
                </Panel>
            )}
            <Panel className="overflow-hidden">
                <div className="border-b border-line px-5 py-4">
                    <h2 className="text-[17px] font-semibold">Check the script before it is voiced</h2>
                    <p className="mt-1 text-sm leading-relaxed text-ink-3">
                        Fix any line, then generate the voice. Shorter lines sound more natural. Clear a line to leave it out.
                    </p>
                </div>
                <ol className="divide-y divide-line">
                    {segments.map((seg, i) => (
                        <li key={i} className={cn('grid gap-x-5 gap-y-2 px-5 py-4 sm:grid-cols-[56px_minmax(0,1fr)]', changed[i] && 'bg-accent-soft/40')}>
                            <span className="font-mono text-xs text-ink-4 tabular sm:pt-1">{clock(seg.start_time)}</span>
                            <div className="min-w-0">
                                <p className="text-[13px] leading-relaxed text-ink-3">{seg.original_text}</p>
                                <textarea
                                    value={texts[i]}
                                    onChange={(e) => setTexts((all) => all.map((t, j) => (j === i ? e.target.value : t)))}
                                    rows={2}
                                    dir={rtl ? 'rtl' : undefined}
                                    disabled={busy}
                                    aria-label={`Line ${i + 1}, ${seg.original_text ?? ''}`}
                                    className={cn(
                                        'mt-2 block w-full resize-y rounded-[var(--radius-control)] border bg-field px-3 py-2 text-[15px] leading-relaxed text-ink outline-none transition-colors placeholder:text-ink-4 focus:border-accent',
                                        changed[i] ? 'border-accent/60' : 'border-line',
                                    )}
                                />
                            </div>
                        </li>
                    ))}
                </ol>
            </Panel>
            <div className="sticky bottom-4 z-10 mt-4 flex items-center justify-between gap-3 rounded-[var(--radius-panel)] border border-line bg-panel px-5 py-3 shadow-[0_8px_30px_rgb(0_0_0/0.35)]">
                <span className="text-sm text-ink-3 tabular" aria-live="polite">
                    {edits === 0 ? `${segments.length} lines, no changes yet` : `${edits} ${edits === 1 ? 'line' : 'lines'} edited`}
                </span>
                <Button onClick={approve} loading={busy}>Generate voice</Button>
            </div>
        </div>
    );
}

/* ── Cultural notes ───────────────────────────────────────────────────── */

export function CulturalNotes({ report, insights }: { report?: CulturalReport; insights: CulturalInsight[] }) {
    return (
        <div className="py-2">
            {report && (report.localization_quality_score != null || report.notes) && (
                <div className="mb-6 flex flex-col gap-3 rounded-[10px] bg-sunken p-4 sm:flex-row sm:items-start sm:gap-5">
                    {report.localization_quality_score != null && (
                        <div className="shrink-0">
                            <div className="text-2xl font-semibold tabular">{report.localization_quality_score}<span className="text-base text-ink-3">/10</span></div>
                            <div className="text-xs text-ink-3">Adaptation score</div>
                        </div>
                    )}
                    {report.notes && <p className="text-sm leading-relaxed text-ink-2">{report.notes}</p>}
                </div>
            )}
            {insights.length === 0 ? (
                <p className="py-6 text-center text-sm text-ink-3">Nothing in this video needed a cultural change.</p>
            ) : (
                <ul className="space-y-3">
                    {insights.map((item, i) => (
                        <li key={i} className="rounded-[10px] border border-line p-4">
                            <div className="flex items-center gap-2 text-xs text-ink-3">
                                {item.type && <span className="rounded-full bg-sunken px-2 py-0.5 font-medium capitalize text-ink-2">{item.type}</span>}
                                {item.timestamp && <span className="font-mono tabular">{clock(item.timestamp)}</span>}
                            </div>
                            <div className="mt-3 grid gap-2 sm:grid-cols-2">
                                <p className="text-sm text-ink-3">{item.context}</p>
                                <p className="text-[15px] font-medium text-accent-strong">{item.adaptation}</p>
                            </div>
                            {item.reasoning && <p className="mt-2 text-[13px] leading-relaxed text-ink-3">{item.reasoning}</p>}
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}

/* ── YouTube details ──────────────────────────────────────────────────── */

function CopyButton({ text, label }: { text: string; label: string }) {
    const [copied, setCopied] = useState(false);
    return (
        <Button variant="ghost" size="sm" aria-label={`Copy ${label}`} onClick={async () => {
            await navigator.clipboard.writeText(text);
            setCopied(true);
            toast.success(`${label} copied`);
            setTimeout(() => setCopied(false), 1800);
        }}>
            {copied ? <Check className="size-3.5" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
            {copied ? 'Copied' : 'Copy'}
        </Button>
    );
}

export function YouTubeDetails({ metadata, loading, error, onGenerate }: {
    metadata: YouTubeMetadata | null; loading: boolean; error: string | null; onGenerate: () => void;
}) {
    if (!metadata) {
        return (
            <div className="flex flex-col items-center py-10 text-center">
                <p className="max-w-sm text-sm text-ink-3">Get a title, description and tags for this video, written in its new language from the dubbed script.</p>
                <Button className="mt-5" onClick={onGenerate} loading={loading}>{loading ? 'Writing' : 'Write YouTube details'}</Button>
                {error && <p className="mt-3 text-sm text-bad" role="alert">{error}</p>}
            </div>
        );
    }
    const fields = [
        { label: 'Title', value: metadata.title },
        { label: 'Description', value: metadata.description },
        { label: 'Tags', value: (metadata.tags ?? []).join(', ') },
    ];
    return (
        <dl className="space-y-5 py-2">
            {fields.map((f) => (
                <div key={f.label}>
                    <div className="mb-1.5 flex items-center justify-between">
                        <dt className="text-xs font-medium text-ink-3">{f.label}</dt>
                        <CopyButton text={f.value} label={f.label} />
                    </div>
                    <dd className="whitespace-pre-line rounded-[10px] border border-line bg-field p-3.5 text-[15px] leading-relaxed">{f.value}</dd>
                </div>
            ))}
            <div className="flex justify-end"><Button variant="secondary" size="sm" onClick={onGenerate} loading={loading}>Write again</Button></div>
        </dl>
    );
}
