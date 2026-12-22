'use client';

import { Suspense, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { useAuth } from '@clerk/nextjs';
import { AudioLines, Clapperboard, Check } from 'lucide-react';
import { Dropzone } from '@/components/dropzone';
import { toast } from 'sonner';
import { Button, PageHeader } from '@/components/ui';
import { errorMessage, startLocalization, uploadVideo } from '@/lib/api';
import { LANGUAGES, SOURCE_LANGUAGES } from '@/lib/languages';
import { cn } from '@/lib/format';

type Output = 'video' | 'audio';

const OUTPUTS: { id: Output; title: string; body: string; icon: typeof Clapperboard }[] = [
    { id: 'video', title: 'Dubbed video', body: 'The full video with the new voice, plus a YouTube audio track, subtitles and a WhatsApp copy.', icon: Clapperboard },
    { id: 'audio', title: 'Audio track only', body: 'Just the dubbed audio as an .aac file to add in YouTube Studio. Faster, no video encode.', icon: AudioLines },
];

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
    return (
        <section className="grid gap-4 border-t border-line py-7 first:border-t-0 first:pt-0 md:grid-cols-[200px_1fr] md:gap-8">
            <h2 className="flex items-baseline gap-2.5 text-[15px] font-semibold">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-sunken text-xs font-semibold text-ink-2 tabular" aria-hidden>{n}</span>
                {title}
            </h2>
            <div className="min-w-0">{children}</div>
        </section>
    );
}

function NewDub() {
    const router = useRouter();
    const params = useSearchParams();
    const { getToken } = useAuth();

    const [file, setFile] = useState<File | null>(null);
    const [languages, setLanguages] = useState<string[]>(['hindi']);
    const [sourceLanguage, setSourceLanguage] = useState('');
    const [output, setOutput] = useState<Output>(params.get('mode') === 'audio' ? 'audio' : 'video');
    const [review, setReview] = useState(false);
    const [progress, setProgress] = useState<number | null>(null);
    const [error, setError] = useState<string | null>(null);

    const busy = progress != null;

    const start = async () => {
        if (!file) return;
        setError(null);
        setProgress(0);
        try {
            const token = await getToken();
            if (!token) throw new Error('Please sign in again.');
            const key = await uploadVideo(file, token, setProgress);
            const targets = LANGUAGES.map((l) => l.code).filter((c) => languages.includes(c));
            const { job_id, job_ids } = await startLocalization(key, targets, token, output === 'audio', review, sourceLanguage);
            if (job_ids && job_ids.length > 1) {
                toast.success(`Dubbing into ${job_ids.length} languages, one after another`);
                router.push('/projects');
            } else {
                router.push(`/projects/${job_id}`);
            }
        } catch (err) {
            setError(errorMessage(err, 'The upload did not finish. Check your connection and try again.'));
            setProgress(null);
        }
    };

    return (
        <div className="max-w-[880px]">
            <PageHeader title="New dub" description="Upload a video in any language and choose the languages to dub it into." />

            <Step n={1} title="Video">
                <Dropzone file={file} onFile={setFile} progress={progress} disabled={busy} />
                <label className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
                    <span className="text-ink-2">Spoken in</span>
                    <select value={sourceLanguage} onChange={(e) => setSourceLanguage(e.target.value)} disabled={busy}
                        className="h-9 rounded-[var(--radius-control)] border border-line bg-field px-3 text-sm text-ink outline-none transition-colors hover:border-line-strong focus:border-accent">
                        <option value="">Detect automatically</option>
                        {SOURCE_LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
                    </select>
                    <span className="text-[13px] text-ink-3">Other languages are detected too.</span>
                </label>
            </Step>

            <Step n={2} title="Language">
                <div role="group" aria-label="Dub into" className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                    {LANGUAGES.map((lang) => {
                        const selected = languages.includes(lang.code);
                        return (
                            <button
                                key={lang.code}
                                type="button"
                                aria-pressed={selected}
                                aria-label={lang.name}
                                disabled={busy}
                                onClick={() => setLanguages((all) => selected
                                    ? (all.length > 1 ? all.filter((c) => c !== lang.code) : all)
                                    : [...all, lang.code])}
                                className={cn(
                                    'relative flex h-[76px] flex-col items-start justify-between rounded-[10px] border px-3 py-2.5 text-left transition-colors duration-150',
                                    selected ? 'border-accent bg-accent-soft' : 'border-line bg-panel hover:border-line-strong hover:bg-hover',
                                )}
                            >
                                <span className={cn('text-lg leading-none', selected ? 'text-accent-strong' : 'text-ink')}>{lang.native}</span>
                                <span className={cn('text-[13px]', selected ? 'font-medium text-accent-strong' : 'text-ink-3')}>{lang.name}</span>
                                {selected && <Check className="absolute right-2.5 top-2.5 size-4 text-accent-strong" aria-hidden />}
                            </button>
                        );
                    })}
                </div>
                <p className="mt-3 text-[13px] text-ink-3 tabular" aria-live="polite">
                    {languages.length === 1 ? 'Pick more than one to get each as its own project.' : `${languages.length} languages: each becomes its own project, dubbed one after another.`}
                </p>
            </Step>

            <Step n={3} title="Output">
                <div role="radiogroup" aria-label="Output" className="grid gap-2 sm:grid-cols-2">
                    {OUTPUTS.map(({ id, title, body, icon: Icon }) => {
                        const selected = id === output;
                        return (
                            <button
                                key={id}
                                type="button"
                                role="radio"
                                aria-checked={selected}
                                aria-label={title}
                                disabled={busy}
                                onClick={() => setOutput(id)}
                                className={cn(
                                    'flex gap-3 rounded-[10px] border p-4 text-left transition-colors duration-150',
                                    selected ? 'border-accent bg-accent-soft' : 'border-line bg-panel hover:border-line-strong',
                                )}
                            >
                                <Icon className={cn('mt-0.5 size-5 shrink-0', selected ? 'text-accent-strong' : 'text-ink-3')} strokeWidth={1.75} aria-hidden />
                                <span>
                                    <span className="block text-sm font-medium">{title}</span>
                                    <span className="mt-1 block text-[13px] leading-relaxed text-ink-3">{body}</span>
                                </span>
                            </button>
                        );
                    })}
                </div>
                <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-[10px] border border-line bg-panel p-4 transition-colors hover:border-line-strong has-[:checked]:border-accent has-[:checked]:bg-accent-soft">
                    <input type="checkbox" checked={review} onChange={(e) => setReview(e.target.checked)} disabled={busy}
                        className="mt-0.5 size-4 shrink-0 accent-[var(--color-accent)]" />
                    <span>
                        <span className="block text-sm font-medium">Let me check the script first</span>
                        <span className="mt-1 block text-[13px] leading-relaxed text-ink-3">The dub pauses after translation so you can fix any line before it is voiced.</span>
                    </span>
                </label>
            </Step>

            <div className="flex flex-col-reverse items-stretch gap-3 border-t border-line pt-7 sm:flex-row sm:items-center sm:justify-end">
                {error && <p className="text-sm text-bad sm:mr-auto" role="alert">{error}</p>}
                <Button size="lg" onClick={start} disabled={!file} loading={busy} className="sm:min-w-44">
                    {busy ? (progress! < 100 ? 'Uploading' : 'Starting') : 'Start dubbing'}
                </Button>
            </div>
        </div>
    );
}

export default function NewDubPage() {
    return <Suspense><NewDub /></Suspense>;
}
