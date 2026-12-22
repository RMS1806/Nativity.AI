'use client';

import Link from 'next/link';
import { Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { useAuth } from '@clerk/nextjs';
import { AlertCircle, ArrowLeft, ChevronRight, Download, Languages, Scissors, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { Dropzone } from '@/components/dropzone';
import { ConfirmDialog } from '@/components/confirm-dialog';
import { RenameField } from '@/components/rename';
import { Button, LinkButton, PageHeader, Panel, Skeleton, Spinner } from '@/components/ui';
import {
    deleteShort, dismissShortsRun, errorMessage, getJob, getShorts, getShortsRuns, renameProject, renameShort, getShortsSources,
    retryShortsRun, startLocalization, startShortsFromUpload, uploadVideo,
} from '@/lib/api';
import { cn, fileName, formatClock, formatWhen } from '@/lib/format';
import { LANGUAGES, languageName } from '@/lib/languages';
import type { ShortClip, ShortsRun, ShortsSource } from '@/types';

/* ── Shorts being cut ─────────────────────────────────────────────────── */

/** Runs in progress or failed. Polls while one is going; onFinished fires when one completes. */
function useShortsRuns(onFinished?: () => void) {
    const { getToken } = useAuth();
    const [runs, setRuns] = useState<ShortsRun[] | null>(null);
    const previous = useRef<ShortsRun[] | null>(null);
    const finished = useRef(onFinished);
    useEffect(() => { finished.current = onFinished; }, [onFinished]);

    const load = useCallback(() => getShortsRuns(getToken).then((next) => {
        const before = previous.current;
        previous.current = next;
        setRuns(next);
        if (before?.some((r) => r.status !== 'failed' && !next.some((n) => n.run_id === r.run_id))) finished.current?.();
    }, () => setRuns((r) => r ?? [])), [getToken]);

    useEffect(() => { void load(); }, [load]);
    const active = runs?.some((r) => r.status !== 'failed') ?? false;
    useEffect(() => {
        if (!active) return;
        const timer = setInterval(load, 4000);
        return () => clearInterval(timer);
    }, [active, load]);
    return { runs, reload: load };
}

function RunRow({ run, onChanged, showTitle = true }: { run: ShortsRun; onChanged: () => void; showTitle?: boolean }) {
    const { getToken } = useAuth();
    const [busy, setBusy] = useState(false);
    const failed = run.status === 'failed';

    const act = async (action: 'retry' | 'dismiss') => {
        setBusy(true);
        try {
            if (action === 'retry') await retryShortsRun(run.run_id, getToken);
            else await dismissShortsRun(run.run_id, getToken);
            onChanged();
        } catch (err) {
            toast.error(errorMessage(err, action === 'retry' ? 'Could not start again.' : 'Could not dismiss this.'));
        } finally {
            setBusy(false);
        }
    };

    return (
        <li className="flex items-center gap-4 px-5 py-3.5">
            <span className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-sunken">
                {failed ? <AlertCircle className="size-[18px] text-bad" strokeWidth={1.75} aria-hidden /> : <Spinner className="size-[18px] text-accent" />}
            </span>
            <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">
                    {failed ? 'Could not cut Shorts' : 'Cutting Shorts'}{showTitle && <> from {run.source_title}</>}
                </div>
                <div className="mt-0.5 text-[13px] text-ink-3" aria-live="polite">
                    {failed ? (run.error || 'Something went wrong.') : <>{run.message || 'Starting...'} You can leave this page; the Shorts appear here when they are cut.</>}
                </div>
                {!failed && (
                    <div className="mt-2 h-1 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-valuenow={run.progress} aria-valuemin={0} aria-valuemax={100} aria-label="Progress">
                        <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${Math.max(run.progress, 4)}%` }} />
                    </div>
                )}
            </div>
            {failed && (
                <div className="flex shrink-0 items-center gap-1">
                    <Button variant="secondary" size="sm" onClick={() => act('retry')} loading={busy}>Try again</Button>
                    <Button variant="ghost" size="sm" onClick={() => act('dismiss')} disabled={busy}>Dismiss</Button>
                </div>
            )}
        </li>
    );
}

/* ── Cut from a new upload ────────────────────────────────────────────── */

function UploadForShorts({ onStarted }: { onStarted: (sourceId: string) => void }) {
    const { getToken } = useAuth();
    const [file, setFile] = useState<File | null>(null);
    const [progress, setProgress] = useState<number | null>(null);
    const [error, setError] = useState<string | null>(null);

    const start = async () => {
        if (!file) return;
        setError(null);
        setProgress(0);
        try {
            const token = await getToken();
            if (!token) throw new Error('Please sign in again.');
            const key = await uploadVideo(file, token, setProgress);
            const { source_job_id } = await startShortsFromUpload(key, token);
            onStarted(source_job_id);
        } catch (err) {
            setError(errorMessage(err, 'The upload did not finish. Try again.'));
            setProgress(null);
        }
    };

    return (
        <Panel className="mb-8 p-5">
            <h2 className="text-sm font-semibold">Cut Shorts from a video</h2>
            <p className="mb-4 mt-1 text-[13px] text-ink-3">Upload any video. We pick its best 45 to 90 second moments; no dubbing needed.</p>
            <Dropzone file={file} onFile={setFile} progress={progress} disabled={progress != null} />
            <div className="mt-4 flex items-center justify-end gap-3">
                {error && <p className="mr-auto text-sm text-bad" role="alert">{error}</p>}
                <Button onClick={start} disabled={!file} loading={progress != null}>
                    {progress != null ? 'Uploading' : 'Find Shorts'}
                </Button>
            </div>
        </Panel>
    );
}

/* ── One clip ─────────────────────────────────────────────────────────── */

function ClipCard({ clip, onDelete }: { clip: ShortClip; onDelete: (c: ShortClip) => void }) {
    const { getToken } = useAuth();
    const [title, setTitle] = useState(clip.title);
    const [renaming, setRenaming] = useState(false);
    const [dubOpen, setDubOpen] = useState(false);
    const [busyLang, setBusyLang] = useState<string | null>(null);
    const start = Number(clip.start_time_s);
    const end = Number(clip.end_time_s);

    const dub = async (code: string) => {
        setBusyLang(code);
        try {
            const token = await getToken();
            if (!token) throw new Error('Please sign in again.');
            const { job_id } = await startLocalization(clip.s3_key, code, token);
            toast.success(`Dubbing "${clip.title}" into ${languageName(code)}`, {
                action: { label: 'Open', onClick: () => { window.location.href = `/projects/${job_id}`; } },
            });
            setDubOpen(false);
        } catch (err) {
            toast.error(errorMessage(err, 'Could not start the dub.'));
        } finally {
            setBusyLang(null);
        }
    };

    return (
        <li className="flex flex-col overflow-hidden rounded-[var(--radius-panel)] border border-line bg-panel">
            <div className="bg-screen">
                {clip.clip_url && <video src={clip.clip_url} controls playsInline preload="metadata" className="aspect-video w-full" />}
            </div>
            <div className="flex flex-1 flex-col p-4">
                <div className="flex items-start justify-between gap-2">
                    {renaming ? (
                        <RenameField name={title} label="Short name" editing onEditingChange={setRenaming}
                            save={(next) => renameShort(clip.short_id, next, getToken).then((r) => r.title)}
                            onRenamed={(t) => t && setTitle(t)} inputClassName="h-9 text-sm font-medium" />
                    ) : (
                        <>
                            <h3 className="min-w-0 text-sm font-medium leading-snug">{title}</h3>
                            <span className="ml-auto flex shrink-0 items-center gap-1">
                                <span className="font-mono text-xs text-ink-3 tabular">{formatClock(end - start)}</span>
                                <RenameField name={title} editing={false} onEditingChange={setRenaming}
                                    save={async () => title} onRenamed={() => { }} className="-my-1.5 size-8 text-ink-4" />
                            </span>
                        </>
                    )}
                </div>
                <p className="mt-0.5 font-mono text-xs text-ink-4 tabular">{formatClock(start)} to {formatClock(end)}</p>
                {clip.description && <p className="mt-2 line-clamp-2 text-[13px] leading-relaxed text-ink-3">{clip.description}</p>}

                {dubOpen ? (
                    <div className="mt-4">
                        <div className="mb-2 text-xs font-medium text-ink-3">Dub this Short into</div>
                        <div className="flex flex-wrap gap-1.5">
                            {LANGUAGES.map((l) => (
                                <Button key={l.code} variant="secondary" size="sm" onClick={() => dub(l.code)}
                                    loading={busyLang === l.code} disabled={busyLang != null}>{l.name}</Button>
                            ))}
                            <Button variant="ghost" size="sm" onClick={() => setDubOpen(false)} disabled={busyLang != null}>Cancel</Button>
                        </div>
                    </div>
                ) : (
                    <div className="mt-auto flex items-center gap-1 pt-4">
                        <Button variant="secondary" size="sm" onClick={() => setDubOpen(true)}>
                            <Languages className="size-3.5" aria-hidden /> Dub
                        </Button>
                        {clip.clip_url && (
                            <LinkButton href={clip.clip_url} variant="ghost" size="sm" target="_blank" rel="noopener" download aria-label={`Download ${clip.title}`}>
                                <Download className="size-3.5" aria-hidden /> Download
                            </LinkButton>
                        )}
                        <Button variant="ghost" size="sm" className="ml-auto text-ink-3 hover:bg-bad-soft hover:text-bad"
                            onClick={() => onDelete(clip)} aria-label={`Delete ${clip.title}`}>
                            <Trash2 className="size-3.5" aria-hidden />
                        </Button>
                    </div>
                )}
            </div>
        </li>
    );
}

/* ── Clips of one source ──────────────────────────────────────────────── */

function SourceClips({ sourceId, sourceName }: { sourceId: string; sourceName: string | null }) {
    const { getToken } = useAuth();
    const [renamedTo, setRenamedTo] = useState<string | null>(null);
    const [renaming, setRenaming] = useState(false);
    const title = renamedTo ?? sourceName ?? 'Shorts';
    const [clips, setClips] = useState<ShortClip[] | null>(null);
    const [pending, setPending] = useState<ShortClip | null>(null);
    const [deleting, setDeleting] = useState(false);

    const load = useCallback(() => getShorts(sourceId, getToken).then(
        setClips,
        () => setClips((c) => c ?? []),
    ), [sourceId, getToken]);

    useEffect(() => { void load(); }, [load]);
    const { runs, reload: reloadRuns } = useShortsRuns(load);
    const myRuns = runs?.filter((r) => r.source_job_id === sourceId) ?? [];

    const remove = async () => {
        if (!pending) return;
        setDeleting(true);
        try {
            await deleteShort(pending.short_id, getToken);
            setClips((c) => c?.filter((x) => x.short_id !== pending.short_id) ?? null);
            toast.success('Short deleted');
            setPending(null);
        } catch (err) {
            toast.error(errorMessage(err, 'Could not delete the Short.'));
        } finally {
            setDeleting(false);
        }
    };

    return (
        <>
            <Link href="/shorts" className="inline-flex items-center gap-1.5 text-sm text-ink-3 transition-colors hover:text-ink">
                <ArrowLeft className="size-4" aria-hidden /> Shorts
            </Link>
            <div className="mb-8 mt-4">
                <div className="flex min-w-0 items-center gap-1.5">
                    {!renaming && <h1 className="truncate text-[26px] font-semibold leading-tight tracking-[-0.025em]">{title}</h1>}
                    {sourceName && <RenameField name={title} label="video name" editing={renaming} onEditingChange={setRenaming}
                        save={(next) => renameProject(sourceId, next, getToken).then((r) => r.title)}
                        onRenamed={(t) => t && setRenamedTo(t)} inputClassName="h-11 text-[20px] font-semibold" />}
                </div>
                {clips && clips.length > 0 && (
                    <p className="mt-1.5 text-[15px] text-ink-3">{clips.length} {clips.length === 1 ? 'Short' : 'Shorts'}</p>
                )}
            </div>

            {clips === null && (
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {[0, 1, 2].map((i) => <Skeleton key={i} className="aspect-[4/3] rounded-[var(--radius-panel)]" />)}
                </div>
            )}

            {myRuns.length > 0 && (
                <Panel className="mb-6 overflow-hidden">
                    <ul className="divide-y divide-line">
                        {myRuns.map((r) => <RunRow key={r.run_id} run={r} onChanged={reloadRuns} showTitle={false} />)}
                    </ul>
                </Panel>
            )}

            {clips && clips.length === 0 && myRuns.length === 0 && runs !== null && (
                <Panel className="flex flex-col items-center px-6 py-14 text-center">
                    <h2 className="text-[17px] font-semibold">No Shorts here yet</h2>
                    <p className="mt-1.5 max-w-sm text-sm text-ink-3">Shorts cut from this video appear here.</p>
                    <Button variant="secondary" className="mt-5" onClick={load}>Refresh</Button>
                </Panel>
            )}

            {clips && clips.length > 0 && (
                <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {clips.map((c) => <ClipCard key={c.short_id} clip={c} onDelete={setPending} />)}
                </ul>
            )}

            <ConfirmDialog
                open={pending != null}
                title="Delete this Short?"
                body={<><span className="font-medium text-ink">{pending?.title}</span> is removed for good. Dubs already made from it stay in Projects.</>}
                confirmLabel="Delete Short"
                busy={deleting}
                onConfirm={remove}
                onClose={() => !deleting && setPending(null)}
            />
        </>
    );
}

/* ── Page ─────────────────────────────────────────────────────────────── */

function Shorts() {
    const router = useRouter();
    const params = useSearchParams();
    const { getToken } = useAuth();
    const sourceId = params.get('source');
    const [sources, setSources] = useState<ShortsSource[] | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [showUpload, setShowUpload] = useState(params.get('upload') === '1');

    // The source's own name, known even before its first Short exists.
    const [sourceName, setSourceName] = useState<{ id: string; name: string } | null>(null);

    const loadSources = useCallback(() => {
        getShortsSources(getToken).then(setSources).catch((err) => setError(errorMessage(err, 'Could not load your Shorts.')));
    }, [getToken]);
    useEffect(() => { loadSources(); }, [loadSources, sourceId]);
    const { runs, reload: reloadRuns } = useShortsRuns(loadSources);

    useEffect(() => {
        if (!sourceId) return;
        getJob(sourceId, getToken).then((job) => setSourceName({ id: sourceId, name: job.title || fileName(job.input_file) }), () => { });
    }, [sourceId, getToken]);

    if (sourceId) {
        const source = sources?.find((s) => s.source_job_id === sourceId);
        const name = sourceName?.id === sourceId ? sourceName.name : source ? (source.display_name || fileName(source.input_file)) : null;
        return <SourceClips key={sourceId} sourceId={sourceId} sourceName={name} />;
    }

    return (
        <>
            <PageHeader
                title="Shorts"
                description="Short clips cut from your videos, ready for YouTube Shorts and Reels."
                actions={!showUpload && <Button onClick={() => setShowUpload(true)}><Scissors className="size-4" aria-hidden />Cut from a video</Button>}
            />

            {showUpload && <UploadForShorts onStarted={(id) => router.push(`/shorts?source=${id}&new=1`)} />}

            {error && <Panel className="p-5 text-sm text-bad">{error}</Panel>}

            {runs && runs.length > 0 && (
                <Panel className="mb-6 overflow-hidden">
                    <ul className="divide-y divide-line">
                        {runs.map((r) => <RunRow key={r.run_id} run={r} onChanged={reloadRuns} />)}
                    </ul>
                </Panel>
            )}

            {!sources && !error && (
                <Panel className="divide-y divide-line">
                    {[0, 1].map((i) => <div key={i} className="px-5 py-4"><Skeleton className="h-3.5 w-1/3" /></div>)}
                </Panel>
            )}

            {sources && sources.length === 0 && !showUpload && !runs?.length && (
                <Panel className="flex flex-col items-center px-6 py-16 text-center">
                    <span className="mb-4 grid size-12 place-items-center rounded-full bg-sunken">
                        <Scissors className="size-5 text-ink-2" strokeWidth={1.75} aria-hidden />
                    </span>
                    <h2 className="text-[17px] font-semibold">No Shorts yet</h2>
                    <p className="mt-1.5 max-w-sm text-sm text-ink-3">Open a finished project and choose Cut Shorts, or upload any video here.</p>
                    <Button className="mt-6" onClick={() => setShowUpload(true)}>Cut from a video</Button>
                </Panel>
            )}

            {sources && sources.length > 0 && (
                <Panel className="overflow-hidden">
                    <ul className="divide-y divide-line">
                        {sources.map((s) => (
                            <li key={s.source_job_id} className="relative flex items-center gap-4 px-5 py-3.5 transition-colors duration-150 hover:bg-hover">
                                <span className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-sunken">
                                    <Scissors className="size-[18px] text-ink-2" strokeWidth={1.75} aria-hidden />
                                </span>
                                <div className="min-w-0 flex-1">
                                    <Link href={`/shorts?source=${s.source_job_id}`} className="block truncate text-sm font-medium after:absolute after:inset-0 after:content-['']">
                                        {s.display_name || fileName(s.input_file)}
                                    </Link>
                                    <div className={cn('mt-0.5 truncate text-[13px] text-ink-3 tabular')}>
                                        {s.shorts_count} {Number(s.shorts_count) === 1 ? 'Short' : 'Shorts'}
                                        {s.target_language && s.target_language !== 'original' ? ` · from the ${languageName(s.target_language)} dub` : ' · from an upload'}
                                        {' · '}{formatWhen(s.last_created_at)}
                                    </div>
                                </div>
                                <ChevronRight className="size-4 text-ink-4" aria-hidden />
                            </li>
                        ))}
                    </ul>
                </Panel>
            )}
        </>
    );
}

export default function ShortsPage() {
    return <Suspense><Shorts /></Suspense>;
}
