'use client';

import Link from 'next/link';
import { use, useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useAuth } from '@clerk/nextjs';
import { ArrowLeft, Scissors, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { ConfirmDialog } from '@/components/confirm-dialog';
import { Button, LinkButton, Panel, Skeleton, StatusBadge } from '@/components/ui';
import { RenameField } from '@/components/rename';
import { ComparePlayer, CulturalNotes, DownloadRow, JobProgress, MakeRow, Script, ScriptReview, YouTubeDetails } from '@/components/project-parts';
import { approveScript, deleteProject, errorMessage, makeWhatsAppCopy, reanalyze, renameProject, retryProject, generateMetadata, generateShorts, getJob } from '@/lib/api';
import { cn, fileName, formatSize, formatWhen } from '@/lib/format';
import { languageName } from '@/lib/languages';
import { downloadSrt } from '@/lib/srt-utils';
import type { LocalizationJob, YouTubeMetadata } from '@/types';

type Tab = 'script' | 'notes' | 'youtube';

export default function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
    const { id } = use(params);
    const router = useRouter();
    const { getToken } = useAuth();

    const [job, setJob] = useState<LocalizationJob | null>(null);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [tab, setTab] = useState<Tab>('script');
    const [metadata, setMetadata] = useState<YouTubeMetadata | null>(null);
    const [metaLoading, setMetaLoading] = useState(false);
    const [metaError, setMetaError] = useState<string | null>(null);
    const [confirmDelete, setConfirmDelete] = useState(false);
    const [deleting, setDeleting] = useState(false);
    const [cutting, setCutting] = useState(false);
    const [renaming, setRenaming] = useState(false);
    const [waRequesting, setWaRequesting] = useState(false);
    const [retrying, setRetrying] = useState(false);

    const load = useCallback(() => getJob(id, getToken).then(
        (j) => { setJob(j); setLoadError(null); },
        (err) => setLoadError(errorMessage(err, 'Could not load this project.')),
    ), [id, getToken]);

    useEffect(() => { void load(); }, [load]);

    const running = job != null && !['complete', 'failed', 'review'].includes(job.status);
    useEffect(() => {
        if (!running) return;
        const timer = setInterval(load, 3000);
        return () => clearInterval(timer);
    }, [running, load]);

    // WhatsApp copies are made on request; poll until the file is ready.
    const waStatus = job?.results?.whatsapp_status;
    const waMaking = !job?.results?.whatsapp_url && waStatus === 'processing';
    useEffect(() => {
        if (!waMaking) return;
        const timer = setInterval(load, 4000);
        return () => clearInterval(timer);
    }, [waMaking, load]);

    const makeWhatsApp = async () => {
        setWaRequesting(true);
        try {
            await makeWhatsAppCopy(id, getToken);
            await load();
        } catch (err) {
            toast.error(errorMessage(err, 'Could not start the WhatsApp copy.'));
        } finally {
            setWaRequesting(false);
        }
    };

    const approve = async (lines: { index: number; translated_text: string }[]) => {
        try {
            await approveScript(id, lines, getToken);
            toast.success('Generating the voice');
            await load();
        } catch (err) {
            toast.error(errorMessage(err, 'Could not start the voice.'));
        }
    };

    const listenAgain = async (sourceLanguage: string) => {
        try {
            await reanalyze(id, sourceLanguage, getToken);
            await load();
        } catch (err) {
            toast.error(errorMessage(err, 'Could not start again.'));
        }
    };

    const retry = async () => {
        setRetrying(true);
        try {
            const { job_id } = await retryProject(id, getToken);
            router.replace(`/projects/${job_id}`);
        } catch (err) {
            toast.error(errorMessage(err, 'Could not start the dub again.'));
            setRetrying(false);
        }
    };

    const writeMetadata = async () => {
        setMetaLoading(true);
        setMetaError(null);
        try {
            setMetadata(await generateMetadata(id, getToken));
        } catch (err) {
            setMetaError(errorMessage(err, 'Could not write the details. Try again in a minute.'));
        } finally {
            setMetaLoading(false);
        }
    };

    const cutShorts = async () => {
        setCutting(true);
        try {
            await generateShorts(id, getToken);
            router.push(`/shorts?source=${id}&new=1`);
        } catch (err) {
            toast.error(errorMessage(err, 'Could not start cutting Shorts.'));
            setCutting(false);
        }
    };

    const remove = async () => {
        setDeleting(true);
        try {
            await deleteProject(id, getToken);
            toast.success('Project deleted');
            router.push('/projects');
        } catch (err) {
            toast.error(errorMessage(err, 'Could not delete the project.'));
            setDeleting(false);
        }
    };

    if (loadError && !job) {
        return (
            <Panel className="mx-auto mt-10 max-w-md p-8 text-center">
                <h1 className="text-[17px] font-semibold">This project could not be opened</h1>
                <p className="mt-2 text-sm text-ink-3">{loadError}</p>
                <LinkButton href="/projects" variant="secondary" className="mt-6">Back to projects</LinkButton>
            </Panel>
        );
    }

    if (!job) {
        return (
            <div className="space-y-6">
                <Skeleton className="h-4 w-24" />
                <Skeleton className="h-8 w-1/2" />
                <Skeleton className="aspect-video w-full max-w-3xl rounded-[var(--radius-panel)]" />
            </div>
        );
    }

    const results = job.results;
    const audioOnly = job.job_type === 'audio_dub';
    const name = job.title || fileName(job.input_file);
    const segments = results?.segments ?? [];
    const lang = languageName(job.target_language);
    const base = name.replace(/\.[^.]+$/, '');

    return (
        <>
            <Link href="/projects" className="inline-flex items-center gap-1.5 text-sm text-ink-3 transition-colors hover:text-ink">
                <ArrowLeft className="size-4" aria-hidden /> Projects
            </Link>

            <div className="mt-4 mb-8 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0">
                    <div className="flex min-w-0 items-center gap-1.5">
                        {!renaming && <h1 className="truncate text-[26px] font-semibold leading-tight tracking-[-0.025em]">{name}</h1>}
                        <RenameField
                            name={name}
                            save={(next) => renameProject(id, next, getToken).then((r) => r.title)}
                            allowEmpty
                            label="project name"
                            editing={renaming}
                            onEditingChange={setRenaming}
                            inputClassName="h-11 text-[20px] font-semibold"
                            onRenamed={(title) => setJob((j) => j && { ...j, title })}
                        />
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-ink-3">
                        <StatusBadge status={job.status} />
                        <span>{lang}</span><span aria-hidden>·</span>
                        <span>{audioOnly ? 'Audio track' : 'Dubbed video'}</span>
                        {job.created_at && <><span aria-hidden>·</span><span>{formatWhen(job.created_at)}</span></>}
                    </div>
                </div>
                {!running && (
                    <Button variant="secondary" onClick={() => setConfirmDelete(true)} className="self-start">
                        <Trash2 className="size-4" aria-hidden /> Delete
                    </Button>
                )}
            </div>

            {running && (
                <div className="max-w-2xl">
                    <JobProgress status={job.status} progress={job.progress} message={job.message} />
                </div>
            )}

            {job.status === 'review' && job.review && (
                <ScriptReview key={job.review.source_language ?? ''} segments={job.review.segments} rtl={job.target_language === 'urdu'}
                    heard={job.review.source_language} unsure={job.review.source_unsure} onApprove={approve} onReanalyze={listenAgain} />
            )}

            {job.status === 'failed' && (
                <Panel className="max-w-2xl p-6 sm:p-8">
                    <h2 className="text-[17px] font-semibold">This dub did not finish</h2>
                    <p className="mt-2 text-sm leading-relaxed text-ink-2">{job.error || job.message || 'Something went wrong while processing.'}</p>
                    <p className="mt-2 text-sm text-ink-3">Your video is still uploaded, so trying again starts straight away.</p>
                    <div className="mt-6 flex gap-2">
                        <Button onClick={retry} loading={retrying}>Try again</Button>
                        <LinkButton href="/projects" variant="secondary">Back to projects</LinkButton>
                    </div>
                </Panel>
            )}

            {job.status === 'complete' && results && (
                <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-x-8 lg:gap-y-10">
                    <div className="min-w-0 lg:col-start-1 lg:row-start-1">
                        {audioOnly ? (
                            <Panel className="p-5">
                                <div className="mb-3 text-sm font-medium">{lang} audio track</div>
                                {results.dub_audio_url && <audio controls src={results.dub_audio_url} className="w-full" preload="metadata" />}
                                <p className="mt-3 text-[13px] text-ink-3">In YouTube Studio, open the video, choose Languages, then Add audio track and upload this file.</p>
                            </Panel>
                        ) : (
                            results.output_url && <ComparePlayer dubbedUrl={results.output_url} originalUrl={job.input_url} />
                        )}
                    </div>

                    <aside className="space-y-4 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:sticky lg:top-10 lg:self-start">
                        <Panel className="overflow-hidden">
                            <h2 className="border-b border-line px-4 py-3 text-sm font-semibold">Downloads</h2>
                            <div className="divide-y divide-line">
                                {!audioOnly && results.output_url && (
                                    <DownloadRow title="Dubbed video" detail={`MP4${results.file_size_mb ? ` · ${formatSize(results.file_size_mb)}` : ''}`} href={results.output_url} />
                                )}
                                {results.dub_audio_url && (
                                    <DownloadRow title="YouTube audio track" detail="AAC · add in YouTube Studio" href={results.dub_audio_url} />
                                )}
                                {results.whatsapp_url ? (
                                    <DownloadRow title="WhatsApp copy" detail="MP4 · under 16 MB" href={results.whatsapp_url} />
                                ) : !audioOnly && (results.file_size_mb ?? 0) > 15 && (
                                    <MakeRow
                                        title="WhatsApp copy"
                                        busy={waMaking || waRequesting}
                                        onClick={makeWhatsApp}
                                        detail={waMaking || waRequesting
                                            ? 'Making it, this takes a few minutes'
                                            : waStatus === 'failed' ? 'That did not work. Try again.' : 'MP4 under 16 MB, made when you ask'}
                                    />
                                )}
                                {segments.length > 0 && (
                                    <DownloadRow title="Subtitles" detail="SRT · for YouTube and editors" onClick={() => downloadSrt(segments, `${base}-${job.target_language}`)} />
                                )}
                                {results.subtitle_url && (
                                    <DownloadRow title="Web subtitles" detail="VTT · for web players" href={results.subtitle_url} />
                                )}
                            </div>
                        </Panel>

                        {!audioOnly && (
                            <Panel className="p-4">
                                <h2 className="text-sm font-semibold">Shorts</h2>
                                <p className="mt-1 text-[13px] leading-relaxed text-ink-3">Pick the best 45 to 90 second moments from this video and cut them as Shorts.</p>
                                <Button variant="secondary" className="mt-3 w-full" onClick={cutShorts} loading={cutting}>
                                    <Scissors className="size-4" aria-hidden /> Cut Shorts
                                </Button>
                            </Panel>
                        )}

                        {(results.segments_count || results.words_localized) ? (
                            <p className="px-1 text-[13px] text-ink-3 tabular">
                                {results.segments_count} lines · {results.words_localized?.toLocaleString('en-IN')} words in {lang}
                            </p>
                        ) : null}
                    </aside>

                    <div className="min-w-0 lg:col-start-1 lg:row-start-2">
                            <div className="flex gap-1 border-b border-line" role="tablist" aria-label="Project details">
                                {([
                                    ['script', 'Script'],
                                    ['notes', 'Cultural notes'],
                                    ['youtube', 'YouTube details'],
                                ] as [Tab, string][]).map(([value, label]) => (
                                    <button key={value} type="button" role="tab" id={`tab-${value}`} aria-selected={tab === value}
                                        aria-controls={`panel-${value}`} onClick={() => setTab(value)}
                                        className={cn('-mb-px h-10 border-b-2 px-3 text-sm transition-colors duration-150',
                                            tab === value ? 'border-ink font-medium text-ink' : 'border-transparent text-ink-3 hover:text-ink')}>
                                        {label}
                                    </button>
                                ))}
                            </div>
                            <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="pt-4">
                                {tab === 'script' && <Script segments={segments} />}
                                {tab === 'notes' && <CulturalNotes report={results.cultural_report} insights={results.cultural_analysis ?? []} />}
                                {tab === 'youtube' && <YouTubeDetails metadata={metadata} loading={metaLoading} error={metaError} onGenerate={writeMetadata} />}
                            </div>
                        </div>
                </div>
            )}

            <ConfirmDialog
                open={confirmDelete}
                title="Delete this project?"
                body={<>The dubbed files for <span className="font-medium text-ink">{name}</span>, and any Shorts cut from it, are removed for good.</>}
                confirmLabel="Delete project"
                busy={deleting}
                onConfirm={remove}
                onClose={() => !deleting && setConfirmDelete(false)}
            />
        </>
    );
}
