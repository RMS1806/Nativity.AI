'use client';

import Link from 'next/link';
import { ConfirmDialog } from '@/components/confirm-dialog';
import { RenameField } from '@/components/rename';
import { useCallback, useEffect, useState } from 'react';
import { useAuth } from '@clerk/nextjs';
import { AudioLines, ChevronRight, Clapperboard, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { LinkButton, PageHeader, Panel, Skeleton, StatusBadge } from '@/components/ui';
import { deleteProject, errorMessage, getHistory, renameProject } from '@/lib/api';
import { cn, fileName, formatSize, formatWhen } from '@/lib/format';
import { languageName } from '@/lib/languages';
import type { HistoryResponse, Project } from '@/types';

const PROCESSING = ['pending', 'analyzing', 'generating_audio', 'stitching'];

function ProjectRow({ project, onDelete, onRenamed }:
    { project: Project; onDelete: (p: Project) => void; onRenamed: (jobId: string, title: string | null) => void }) {
    const audio = project.job_type === 'audio_dub';
    const Icon = audio ? AudioLines : Clapperboard;
    const name = project.title || fileName(project.input_file);
    const [renaming, setRenaming] = useState(false);
    const { getToken } = useAuth();
    const save = (next: string) => renameProject(project.job_id, next, getToken).then((r) => r.title);
    return (
        <li className="group relative flex items-center gap-4 px-4 py-3.5 transition-colors duration-150 hover:bg-hover sm:px-5">
            <span className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-sunken">
                <Icon className="size-[18px] text-ink-2" strokeWidth={1.75} aria-hidden />
            </span>
            <div className="min-w-0 flex-1">
                {renaming ? (
                    <div className="relative z-10 flex">
                        <RenameField name={name} save={save} allowEmpty label="project name" editing onEditingChange={setRenaming}
                            inputClassName="h-9 text-sm font-medium" onRenamed={(title) => onRenamed(project.job_id, title)} />
                    </div>
                ) : (
                    <Link href={`/projects/${project.job_id}`} className="block truncate text-sm font-medium after:absolute after:inset-0 after:content-['']">
                        {name}
                    </Link>
                )}
                <div className="mt-0.5 truncate text-[13px] text-ink-3 tabular">
                    {languageName(project.target_language)} · {audio ? 'Audio track' : 'Video'}
                    {project.file_size_mb ? ` · ${formatSize(project.file_size_mb)}` : ''} · {formatWhen(project.created_at)}
                </div>
            </div>
            {!renaming && <StatusBadge status={project.status} />}
            {!renaming && (
                <RenameField name={name} save={save} editing={false} onEditingChange={setRenaming} onRenamed={() => { }}
                    className="relative z-10 size-9 text-ink-4 sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100" />
            )}
            <button
                type="button"
                onClick={() => onDelete(project)}
                aria-label={`Delete ${name}`}
                className="relative z-10 grid size-9 place-items-center rounded-[var(--radius-control)] text-ink-4 opacity-100 transition-colors hover:bg-bad-soft hover:text-bad sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100"
            >
                <Trash2 className="size-4" />
            </button>
            <ChevronRight className="hidden size-4 text-ink-4 sm:block" aria-hidden />
        </li>
    );
}

export default function ProjectsPage() {
    const { getToken } = useAuth();
    const [data, setData] = useState<HistoryResponse | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [pending, setPending] = useState<Project | null>(null);
    const [deleting, setDeleting] = useState(false);

    const load = useCallback(() => getHistory(getToken).then(
        (d) => { setData(d); setError(null); },
        (err) => setError(errorMessage(err, 'Could not load your projects.')),
    ), [getToken]);

    useEffect(() => { void load(); }, [load]);

    // Refresh while anything is still processing.
    const processing = data?.videos.some((v) => PROCESSING.includes(v.status));
    useEffect(() => {
        if (!processing) return;
        const id = setInterval(load, 5000);
        return () => clearInterval(id);
    }, [processing, load]);

    const confirmDelete = async () => {
        if (!pending) return;
        setDeleting(true);
        try {
            await deleteProject(pending.job_id, getToken);
            setData((d) => d && { ...d, videos: d.videos.filter((v) => v.job_id !== pending.job_id), count: d.count - 1 });
            void load(); // refresh the totals
            toast.success('Project deleted');
            setPending(null);
        } catch (err) {
            toast.error(errorMessage(err, 'Could not delete the project.'));
        } finally {
            setDeleting(false);
        }
    };

    const videos = data?.videos ?? [];

    return (
        <>
            <PageHeader
                title="Projects"
                description={data && videos.length > 0
                    ? `${videos.length} ${videos.length === 1 ? 'project' : 'projects'} · ${data.stats.words_localized.toLocaleString('en-IN')} words dubbed`
                    : 'Every video you dub appears here.'}
                actions={<LinkButton href="/new"><Plus className="size-4" aria-hidden />New dub</LinkButton>}
            />

            {error && !data && (
                <Panel className="flex items-center justify-between gap-4 p-5">
                    <p className="text-sm text-bad">{error}</p>
                    <button type="button" onClick={load} className="text-sm font-medium underline">Try again</button>
                </Panel>
            )}

            {!data && !error && (
                <Panel className="divide-y divide-line">
                    {[0, 1, 2].map((i) => (
                        <div key={i} className="flex items-center gap-4 px-5 py-3.5">
                            <Skeleton className="size-10 rounded-[10px]" />
                            <div className="flex-1 space-y-2"><Skeleton className="h-3.5 w-1/3" /><Skeleton className="h-3 w-1/4" /></div>
                        </div>
                    ))}
                </Panel>
            )}

            {data && videos.length === 0 && (
                <Panel className="flex flex-col items-center px-6 py-16 text-center">
                    <span className="mb-4 grid size-12 place-items-center rounded-full bg-sunken">
                        <Clapperboard className="size-5 text-ink-2" strokeWidth={1.75} aria-hidden />
                    </span>
                    <h2 className="text-[17px] font-semibold">No projects yet</h2>
                    <p className="mt-1.5 max-w-sm text-sm text-ink-3">
                        Upload an English video and you will get it back in Hindi, Tamil, Bengali, Telugu, Marathi or four more Indian languages.
                    </p>
                    <LinkButton href="/new" className="mt-6">Start your first dub</LinkButton>
                </Panel>
            )}

            {videos.length > 0 && (
                <Panel className="overflow-hidden">
                    <ul className={cn('divide-y divide-line')}>
                        {videos.map((p) => <ProjectRow key={p.job_id} project={p} onDelete={setPending}
                            onRenamed={(id, title) => setData((d) => d && { ...d, videos: d.videos.map((v) => v.job_id === id ? { ...v, title } : v) })} />)}
                    </ul>
                </Panel>
            )}

            <ConfirmDialog
                open={pending != null}
                title="Delete this project?"
                body={<>The dubbed files for <span className="font-medium text-ink">{(pending?.title || fileName(pending?.input_file))}</span>, and any Shorts cut from it, are removed for good.</>}
                confirmLabel="Delete project"
                busy={deleting}
                onConfirm={confirmDelete}
                onClose={() => !deleting && setPending(null)}
            />
        </>
    );
}
