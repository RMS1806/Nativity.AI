'use client';

import { useState, useEffect, useCallback } from 'react';
import { useAuth, UserButton } from '@clerk/nextjs';
import { motion, AnimatePresence } from 'framer-motion';
import {
    Scissors, Home, LayoutDashboard, Music,
    Loader2, Download, ChevronLeft, Trash2, Film,
    AlertCircle, RefreshCw, Play, Globe, Upload, X, Check,
} from 'lucide-react';
import Link from 'next/link';
import { useAuthenticatedApi, ShortsSource, ShortClip } from '@/lib/auth-api';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

const LANGUAGE_NAMES: Record<string, string> = {
    hindi: 'Hindi', tamil: 'Tamil', bengali: 'Bengali',
    telugu: 'Telugu', marathi: 'Marathi', original: 'Original',
};

const LANGUAGES = [
    { code: 'hindi', name: 'Hindi', native: 'हिंदी' },
    { code: 'tamil', name: 'Tamil', native: 'தமிழ்' },
    { code: 'bengali', name: 'Bengali', native: 'বাংলা' },
    { code: 'telugu', name: 'Telugu', native: 'తెలుగు' },
    { code: 'marathi', name: 'Marathi', native: 'मराठी' },
];

const PENDING_JOBS_KEY = 'nativity_pending_shorts_jobs';
const PENDING_UPLOADS_KEY = 'nativity_pending_shorts';

interface PendingJob {
    job_id: string;
    filename: string;
    ts: number;
}

function getPendingJobs(): PendingJob[] {
    try {
        const raw = localStorage.getItem(PENDING_JOBS_KEY);
        return raw ? JSON.parse(raw) : [];
    } catch { return []; }
}

function removePendingJob(job_id: string) {
    try {
        const list = getPendingJobs().filter(j => j.job_id !== job_id);
        localStorage.setItem(PENDING_JOBS_KEY, JSON.stringify(list));
    } catch { /* ignore */ }
}

function getPendingUploads() {
    try {
        const raw = localStorage.getItem(PENDING_UPLOADS_KEY);
        return raw ? JSON.parse(raw) : [];
    } catch { return []; }
}

function clearPendingUploads() {
    try { localStorage.removeItem(PENDING_UPLOADS_KEY); } catch { /* ignore */ }
}

function formatDuration(startS: number, endS: number): string {
    const dur = Math.round(endS - startS);
    const m = Math.floor(dur / 60);
    const s = dur % 60;
    return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

// ── Video player modal ────────────────────────────────────────────────────────

function VideoModal({ url, title, onClose }: { url: string; title: string; onClose: () => void }) {
    return (
        <div
            className="fixed inset-0 z-50 flex items-center justify-center p-4"
            style={{ backgroundColor: 'rgba(26,26,26,0.8)' }}
            onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
        >
            <motion.div
                initial={{ opacity: 0, scale: 0.95 }}
                animate={{ opacity: 1, scale: 1 }}
                className="w-full max-w-2xl bg-white neo-border overflow-hidden"
                style={{ boxShadow: '8px 8px 0px 0px #1A1A1A' }}
            >
                <div className="flex items-center justify-between px-4 py-3" style={{ borderBottom: '2px solid #1A1A1A' }}>
                    <p className="font-bold font-headline text-[#1A1A1A] truncate pr-4">{title}</p>
                    <button
                        onClick={onClose}
                        className="shrink-0 p-1.5 neo-border bg-white hover:bg-[#eee7df] transition-colors"
                    >
                        <X className="w-4 h-4" />
                    </button>
                </div>
                <div className="bg-black">
                    <video
                        src={url}
                        controls
                        autoPlay
                        className="w-full max-h-[60vh]"
                        style={{ display: 'block' }}
                    />
                </div>
            </motion.div>
        </div>
    );
}

// ── Language picker modal ─────────────────────────────────────────────────────

function LocalizeModal({
    clipUrl,
    clipS3Key,
    onClose,
}: {
    clipUrl: string;
    clipS3Key?: string;
    onClose: () => void;
}) {
    const { getToken } = useAuth();
    const [lang, setLang] = useState('hindi');
    const [loading, setLoading] = useState(false);
    const [done, setDone] = useState(false);

    const submit = async () => {
        setLoading(true);
        try {
            const token = await getToken();
            // Determine the file_key: prefer s3_key, else derive from clip URL
            const file_key = clipS3Key || '';
            if (!file_key) throw new Error('No file key for this clip');
            const res = await fetch(`${API_BASE}/api/video/localize`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                },
                body: JSON.stringify({ file_key, target_language: lang }),
            });
            if (!res.ok) {
                const data = await res.json().catch(() => ({}));
                throw new Error(data.detail || 'Failed to start localization');
            }
            setDone(true);
            setTimeout(onClose, 1500);
        } catch (e: any) {
            alert(e.message || 'Failed to start localization');
            setLoading(false);
        }
    };

    return (
        <div
            className="fixed inset-0 z-50 flex items-center justify-center p-4"
            style={{ backgroundColor: 'rgba(26,26,26,0.6)' }}
            onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
        >
            <motion.div
                initial={{ opacity: 0, scale: 0.95, y: 12 }}
                animate={{ opacity: 1, scale: 1, y: 0 }}
                className="w-full max-w-sm bg-white neo-border p-6"
                style={{ boxShadow: '6px 6px 0px 0px #1A1A1A' }}
            >
                {done ? (
                    <div className="flex flex-col items-center gap-3 py-4">
                        <Check className="w-8 h-8 text-green-600" />
                        <p className="font-headline font-bold text-[#1A1A1A]">Localization started!</p>
                        <p className="font-mono-label text-xs text-[#5c403d] text-center">
                            Check your Dashboard for progress.
                        </p>
                    </div>
                ) : (
                    <>
                        <div className="flex items-center justify-between mb-4">
                            <h3 className="font-headline font-bold text-[#1A1A1A]">Localize this short</h3>
                            <button onClick={onClose} className="p-1 hover:bg-[#eee7df] neo-border transition-colors">
                                <X className="w-4 h-4" />
                            </button>
                        </div>
                        <p className="font-mono-label text-xs text-[#5c403d] mb-4">
                            Pick a language — this clip goes through the full pipeline and
                            appears in your Dashboard when done.
                        </p>
                        <div className="flex flex-col gap-2 mb-6">
                            {LANGUAGES.map((l) => (
                                <button
                                    key={l.code}
                                    onClick={() => setLang(l.code)}
                                    className={`flex items-center justify-between px-3 py-2 font-mono-label text-sm neo-border transition-all ${
                                        lang === l.code ? 'text-white' : 'bg-white text-[#1A1A1A] hover:bg-[#eee7df]'
                                    }`}
                                    style={lang === l.code ? { backgroundColor: '#9c48ea', boxShadow: '2px 2px 0 #1A1A1A' } : {}}
                                >
                                    <span>{l.name}</span>
                                    <span className="opacity-70">{l.native}</span>
                                </button>
                            ))}
                        </div>
                        <button
                            onClick={submit}
                            disabled={loading}
                            className="w-full flex items-center justify-center gap-2 py-3 font-mono-label font-bold uppercase tracking-wider neo-border text-white disabled:opacity-50"
                            style={{ backgroundColor: '#9c48ea', boxShadow: '3px 3px 0 #1A1A1A' }}
                        >
                            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Globe className="w-4 h-4" />}
                            {loading ? 'Starting…' : 'Localize Short'}
                        </button>
                    </>
                )}
            </motion.div>
        </div>
    );
}

// ── Clip card ─────────────────────────────────────────────────────────────────

function ClipCard({
    clip,
    onDelete,
}: {
    clip: ShortClip;
    onDelete: (id: string) => void;
}) {
    const [deleting, setDeleting] = useState(false);
    const [showLocalize, setShowLocalize] = useState(false);
    const [showVideo, setShowVideo] = useState(false);
    const api = useAuthenticatedApi();

    const handleDelete = async () => {
        setDeleting(true);
        try {
            await api.delete(`/api/shorts/${clip.short_id}`);
            onDelete(clip.short_id);
        } catch {
            setDeleting(false);
        }
    };

    const handleDownload = () => {
        if (!clip.clip_url) return;
        const a = document.createElement('a');
        a.href = clip.clip_url;
        a.download = `${clip.title.replace(/\s+/g, '_')}.mp4`;
        a.click();
    };

    const duration = formatDuration(clip.start_time_s, clip.end_time_s);

    return (
        <>
            {showVideo && clip.clip_url && (
                <VideoModal
                    url={clip.clip_url}
                    title={clip.title}
                    onClose={() => setShowVideo(false)}
                />
            )}
            {showLocalize && clip.clip_url && (
                <LocalizeModal
                    clipUrl={clip.clip_url}
                    clipS3Key={clip.s3_key}
                    onClose={() => setShowLocalize(false)}
                />
            )}
            <motion.div
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                whileHover={{ y: -2 }}
                className="p-4 bg-white neo-border transition-all"
                style={{ boxShadow: '3px 3px 0px 0px #1A1A1A' }}
            >
                <div className="flex items-start gap-3">
                    <div
                        className="w-10 h-10 neo-border flex items-center justify-center shrink-0 mt-0.5"
                        style={{ backgroundColor: '#eee7df' }}
                    >
                        <Scissors className="w-4 h-4 text-[#5c403d]" />
                    </div>
                    <div className="flex-1 min-w-0">
                        <h4 className="font-bold text-[#1A1A1A] text-sm truncate">{clip.title}</h4>
                        <p className="font-mono-label text-xs text-[#5c403d] mt-0.5">
                            {clip.start_time_s.toFixed(1)}s – {clip.end_time_s.toFixed(1)}s · {duration}
                        </p>
                        {clip.description && (
                            <p className="text-xs text-[#906f6c] mt-1 line-clamp-2">{clip.description}</p>
                        )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0 flex-wrap justify-end">
                        {clip.clip_url && (
                            <>
                                {/* View button — opens inline video modal */}
                                <motion.button
                                    onClick={() => setShowVideo(true)}
                                    whileHover={{ y: -2 }}
                                    whileTap={{ y: 1 }}
                                    className="w-8 h-8 flex items-center justify-center neo-border bg-white text-[#1A1A1A] hover:bg-[#eee7df] transition-colors"
                                    style={{ boxShadow: '2px 2px 0px 0px #1A1A1A' }}
                                    title="View clip"
                                >
                                    <Play className="w-4 h-4" />
                                </motion.button>
                                {/* Download button — forces file download */}
                                <motion.button
                                    onClick={handleDownload}
                                    whileHover={{ y: -2 }}
                                    whileTap={{ y: 1 }}
                                    className="w-8 h-8 flex items-center justify-center neo-border bg-white text-[#1A1A1A] hover:bg-[#eee7df] transition-colors"
                                    style={{ boxShadow: '2px 2px 0px 0px #1A1A1A' }}
                                    title="Download clip"
                                >
                                    <Download className="w-4 h-4" />
                                </motion.button>
                            </>
                        )}
                        {/* Localize short button */}
                        <motion.button
                            onClick={() => setShowLocalize(true)}
                            whileHover={{ y: -2 }}
                            whileTap={{ y: 1 }}
                            className="w-8 h-8 flex items-center justify-center neo-border bg-white text-[#1A1A1A] hover:bg-[#F3EDFF] hover:text-[#8127cf] transition-colors"
                            style={{ boxShadow: '2px 2px 0px 0px #1A1A1A' }}
                            title="Localize this short"
                        >
                            <Globe className="w-4 h-4" />
                        </motion.button>
                        {/* Delete button */}
                        <motion.button
                            onClick={handleDelete}
                            disabled={deleting}
                            whileHover={{ y: -2 }}
                            whileTap={{ y: 1 }}
                            className="w-8 h-8 flex items-center justify-center neo-border bg-white text-[#1A1A1A] hover:bg-[#FF2D78] hover:text-white transition-colors disabled:opacity-50"
                            style={{ boxShadow: '2px 2px 0px 0px #1A1A1A' }}
                            title="Delete clip"
                        >
                            {deleting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
                        </motion.button>
                    </div>
                </div>
            </motion.div>
        </>
    );
}

// ── Generating placeholder card ───────────────────────────────────────────────

function GeneratingCard({ filename }: { filename: string }) {
    return (
        <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            className="p-5 bg-white neo-border"
            style={{ boxShadow: '4px 4px 0px 0px #1A1A1A' }}
        >
            <div className="flex items-start gap-4">
                <div
                    className="w-12 h-12 neo-border flex items-center justify-center shrink-0"
                    style={{ backgroundColor: '#F3EDFF' }}
                >
                    <Loader2 className="w-6 h-6 text-[#8127cf] animate-spin" />
                </div>
                <div className="flex-1 min-w-0">
                    <h3 className="font-bold text-[#1A1A1A] truncate font-headline">{filename || 'Video'}</h3>
                    <div className="flex items-center gap-2 mt-1">
                        <span
                            className="px-2 py-0.5 font-mono-label text-[11px] neo-border text-white font-bold"
                            style={{ backgroundColor: '#8127cf', borderRadius: '9999px' }}
                        >
                            Generating
                        </span>
                        <span className="font-mono-label text-xs text-[#5c403d]">
                            Analysing video &amp; extracting clips…
                        </span>
                    </div>
                    {/* Animated progress bar */}
                    <div className="mt-3 w-full h-1.5 neo-border bg-[#eee7df] overflow-hidden">
                        <motion.div
                            className="h-full"
                            style={{ backgroundColor: '#9c48ea' }}
                            animate={{ x: ['-100%', '100%'] }}
                            transition={{ repeat: Infinity, duration: 1.6, ease: 'easeInOut' }}
                        />
                    </div>
                </div>
            </div>
        </motion.div>
    );
}

// ── Source card ───────────────────────────────────────────────────────────────

function SourceCard({
    source,
    pending,
    onSelect,
}: {
    source: ShortsSource;
    pending: boolean;
    onSelect: () => void;
}) {
    const fileName = (source.input_file || '').split('/').pop() || 'Video';
    const lang = LANGUAGE_NAMES[source.target_language] || source.target_language;

    return (
        <motion.div
            whileHover={{ y: -4, x: -2 }}
            onClick={onSelect}
            className="p-5 bg-white neo-border cursor-pointer transition-all"
            style={{ boxShadow: '4px 4px 0px 0px #1A1A1A' }}
        >
            <div className="flex items-start gap-4">
                <div
                    className="w-12 h-12 neo-border flex items-center justify-center shrink-0"
                    style={{ backgroundColor: '#F3EDFF' }}
                >
                    {pending
                        ? <Loader2 className="w-6 h-6 text-[#8127cf] animate-spin" />
                        : <Film className="w-6 h-6 text-[#8127cf]" />
                    }
                </div>
                <div className="min-w-0 flex-1">
                    <h3 className="font-bold text-[#1A1A1A] truncate font-headline">{fileName}</h3>
                    <div className="flex items-center gap-2 mt-1 flex-wrap">
                        <span
                            className="px-2 py-0.5 font-mono-label text-[11px] neo-border text-white font-bold"
                            style={{ backgroundColor: '#8127cf', borderRadius: '9999px' }}
                        >
                            {lang}
                        </span>
                        {pending ? (
                            <span className="font-mono-label text-xs text-[#9c48ea] font-bold">Generating…</span>
                        ) : (
                            <span className="font-mono-label text-xs text-[#5c403d]">
                                {source.shorts_count} clip{source.shorts_count !== 1 ? 's' : ''}
                            </span>
                        )}
                    </div>
                </div>
                {!pending && <ChevronLeft className="w-4 h-4 text-[#5c403d] rotate-180 shrink-0 mt-1" />}
            </div>
        </motion.div>
    );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function ShortsPage() {
    const api = useAuthenticatedApi();

    const [sources, setSources] = useState<ShortsSource[]>([]);
    const [loadingSources, setLoadingSources] = useState(true);
    const [sourcesError, setSourcesError] = useState('');

    const [selectedSource, setSelectedSource] = useState<ShortsSource | null>(null);
    const [clips, setClips] = useState<ShortClip[]>([]);
    const [loadingClips, setLoadingClips] = useState(false);
    const [clipsError, setClipsError] = useState('');

    // Pending jobs: source_job_ids that are currently being generated
    const [pendingJobIds, setPendingJobIds] = useState<Set<string>>(new Set());
    const [pendingJobsList, setPendingJobsList] = useState<PendingJob[]>([]);
    const [pendingUploadCount, setPendingUploadCount] = useState(0);

    // Check localStorage for pending generations and prune ones that now have sources
    const syncPending = useCallback((sourcesLoaded: ShortsSource[]) => {
        const jobs = getPendingJobs();
        const uploads = getPendingUploads();

        const sourceIds = new Set(sourcesLoaded.map(s => s.source_job_id));

        // Prune jobs that now appear in sources
        const stillPending = jobs.filter(j => !sourceIds.has(j.job_id));
        localStorage.setItem(PENDING_JOBS_KEY, JSON.stringify(stillPending));

        // Pending uploads (from /shorts-upload) don't have job_ids yet —
        // clear them once any new source appears (rough heuristic)
        let uploadCount = uploads.length;
        if (uploadCount > 0 && sourcesLoaded.length > 0) {
            clearPendingUploads();
            uploadCount = 0;
        }

        setPendingJobIds(new Set(stillPending.map(j => j.job_id)));
        setPendingJobsList(stillPending);
        setPendingUploadCount(uploadCount);
    }, []);

    const fetchSources = useCallback(async () => {
        setLoadingSources(true);
        setSourcesError('');
        try {
            const res = await api.get('/api/shorts/sources');
            const loaded: ShortsSource[] = res.data?.sources || [];
            setSources(loaded);
            syncPending(loaded);
        } catch {
            setSourcesError('Failed to load sources');
        } finally {
            setLoadingSources(false);
        }
    }, [api, syncPending]);

    const fetchClips = useCallback(async (sourceJobId: string) => {
        setLoadingClips(true);
        setClipsError('');
        try {
            const res = await api.get(`/api/shorts/source/${sourceJobId}`);
            setClips(res.data?.shorts || []);
        } catch {
            setClipsError('Failed to load clips');
        } finally {
            setLoadingClips(false);
        }
    }, [api]);

    // Seed pending state immediately from localStorage so cards appear before the first fetch
    useEffect(() => {
        const jobs = getPendingJobs();
        const uploads = getPendingUploads();
        setPendingJobIds(new Set(jobs.map(j => j.job_id)));
        setPendingJobsList(jobs);
        setPendingUploadCount(uploads.length);
    }, []);

    useEffect(() => { fetchSources(); }, [fetchSources]);

    // Poll every 10s while there are pending generations
    useEffect(() => {
        const hasPending = pendingJobIds.size > 0 || getPendingUploads().length > 0;
        if (!hasPending) return;
        const id = setInterval(() => fetchSources(), 10000);
        return () => clearInterval(id);
    }, [pendingJobIds, fetchSources]);

    const handleSelectSource = (source: ShortsSource) => {
        if (pendingJobIds.has(source.source_job_id)) return; // still generating
        setSelectedSource(source);
        setClips([]);
        fetchClips(source.source_job_id);
    };

    const handleBack = () => {
        setSelectedSource(null);
        setClips([]);
        setClipsError('');
    };

    const handleDeleteClip = (shortId: string) => {
        setClips(prev => prev.filter(c => c.short_id !== shortId));
        if (selectedSource) {
            setSources(prev =>
                prev.map(s =>
                    s.source_job_id === selectedSource.source_job_id
                        ? { ...s, shorts_count: Math.max(0, s.shorts_count - 1) }
                        : s
                )
            );
        }
    };

    const hasPendingUploads = pendingUploadCount > 0;
    const showGeneratingBanner = pendingJobIds.size > 0 || hasPendingUploads;

    const sidebar = (
        <aside
            className="hidden lg:flex flex-col w-64 p-6 shrink-0"
            style={{ borderRight: '3px solid #1A1A1A', backgroundColor: '#fff' }}
        >
            <div className="mb-6 mt-2 px-4">
                <h1 className="text-xl font-bold font-headline text-[#1A1A1A]">Creator Studio</h1>
                <p className="font-mono-label text-[#5c403d] mt-1">Localization Hub</p>
            </div>
            <nav className="flex-1 space-y-2">
                <Link
                    href="/"
                    className="flex items-center gap-3 px-4 py-3 font-mono-label text-[#1A1A1A] hover:bg-[#eee7df] hover:translate-x-1 transition-all"
                >
                    <Home className="w-5 h-5" />
                    Home
                </Link>
                <Link
                    href="/dashboard"
                    className="flex items-center gap-3 px-4 py-3 font-mono-label text-[#1A1A1A] hover:bg-[#eee7df] hover:translate-x-1 transition-all"
                >
                    <LayoutDashboard className="w-5 h-5" />
                    Dashboard
                </Link>
                <Link
                    href="/audio-dub"
                    className="flex items-center gap-3 px-4 py-3 font-mono-label text-[#1A1A1A] hover:bg-[#eee7df] hover:translate-x-1 transition-all"
                >
                    <Music className="w-5 h-5" />
                    Audio Dub
                </Link>
                <div
                    className="flex items-center gap-3 px-4 py-3 font-mono-label text-white neo-border"
                    style={{ backgroundColor: '#9c48ea', boxShadow: '4px 4px 0px 0px #1A1A1A' }}
                >
                    <Scissors className="w-5 h-5" />
                    Shorts
                </div>
                <Link
                    href="/shorts-upload"
                    className="flex items-center gap-3 px-4 py-3 font-mono-label text-[#1A1A1A] hover:bg-[#eee7df] hover:translate-x-1 transition-all"
                >
                    <Upload className="w-5 h-5" />
                    Shorts Upload
                </Link>
            </nav>
            <div className="mt-auto pt-4" style={{ borderTop: '3px solid #1A1A1A' }}>
                <UserButton afterSignOutUrl="/" />
            </div>
        </aside>
    );

    return (
        <div className="min-h-screen flex" style={{ backgroundColor: '#f4ede5' }}>
            {sidebar}

            <main className="flex-1 p-6 lg:p-10">
                {/* Header */}
                <motion.div
                    initial={{ opacity: 0, y: -16 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="mb-6 flex items-center gap-4"
                >
                    {selectedSource && (
                        <motion.button
                            onClick={handleBack}
                            whileHover={{ x: -2 }}
                            className="p-2 neo-border bg-white text-[#1A1A1A] hover:bg-[#eee7df] transition-colors"
                            style={{ boxShadow: '2px 2px 0px 0px #1A1A1A' }}
                        >
                            <ChevronLeft className="w-5 h-5" />
                        </motion.button>
                    )}
                    <div className="flex items-center gap-3">
                        <div className="p-2 neo-border" style={{ backgroundColor: '#9c48ea' }}>
                            <Scissors className="w-6 h-6 text-white" />
                        </div>
                        <div>
                            <h2 className="text-2xl font-bold font-headline text-[#1A1A1A]">
                                {selectedSource
                                    ? (selectedSource.input_file || '').split('/').pop() || 'Clips'
                                    : 'Shorts'}
                            </h2>
                            {!selectedSource && (
                                <p className="font-mono-label text-[#5c403d] text-sm">
                                    Clip highlights from your videos
                                </p>
                            )}
                            {selectedSource && (
                                <p className="font-mono-label text-[#5c403d] text-sm">
                                    {clips.length} clip{clips.length !== 1 ? 's' : ''} extracted
                                </p>
                            )}
                        </div>
                    </div>
                    <div className="ml-auto flex items-center gap-2">
                        {selectedSource && (
                            <motion.button
                                onClick={() => fetchClips(selectedSource.source_job_id)}
                                whileHover={{ rotate: 180 }}
                                className="p-2 neo-border bg-white text-[#1A1A1A] hover:bg-[#eee7df] transition-colors"
                                style={{ boxShadow: '2px 2px 0px 0px #1A1A1A' }}
                                title="Refresh clips"
                            >
                                <RefreshCw className={`w-4 h-4 ${loadingClips ? 'animate-spin' : ''}`} />
                            </motion.button>
                        )}
                        {!selectedSource && (
                            <Link href="/shorts-upload">
                                <motion.div
                                    whileHover={{ y: -2, x: -2 }}
                                    whileTap={{ y: 1, x: 1 }}
                                    className="flex items-center gap-2 px-4 py-2 font-mono-label text-sm font-bold neo-border text-white cursor-pointer"
                                    style={{ backgroundColor: '#9c48ea', boxShadow: '3px 3px 0 #1A1A1A' }}
                                >
                                    <Upload className="w-4 h-4" />
                                    Upload for Shorts
                                </motion.div>
                            </Link>
                        )}
                    </div>
                </motion.div>

                {/* Generating cards — shown above sources while generation is in-flight */}

                {/* Source list view */}
                {!selectedSource && (
                    <div>
                        {loadingSources && (
                            <div className="flex items-center gap-3 py-12 justify-center">
                                <Loader2 className="w-5 h-5 animate-spin text-[#8127cf]" />
                                <span className="font-mono-label text-[#5c403d]">Loading sources...</span>
                            </div>
                        )}
                        {sourcesError && (
                            <div className="flex items-center gap-3 p-4 neo-border text-white mb-4"
                                style={{ backgroundColor: '#FF2D78' }}>
                                <AlertCircle className="w-4 h-4" />
                                <span className="font-mono-label text-sm">{sourcesError}</span>
                            </div>
                        )}
                        {!loadingSources && !sourcesError && sources.length === 0 && pendingJobIds.size === 0 && !hasPendingUploads && (
                            <div className="text-center py-20">
                                <div
                                    className="w-16 h-16 mx-auto mb-4 neo-border neo-shadow flex items-center justify-center"
                                    style={{ backgroundColor: '#F3EDFF' }}
                                >
                                    <Scissors className="w-8 h-8 text-[#8127cf]" />
                                </div>
                                <h3 className="text-lg font-bold text-[#1A1A1A] mb-2 font-headline">
                                    No shorts yet
                                </h3>
                                <p className="text-[#5c403d] font-mono-label text-sm mb-6">
                                    Upload a raw video to generate shorts, or go to the Dashboard
                                    <br />and click the scissors icon on any completed video.
                                </p>
                                <div className="flex items-center justify-center gap-3 flex-wrap">
                                    <Link href="/shorts-upload">
                                        <motion.div
                                            whileHover={{ y: -2, x: -2 }}
                                            whileTap={{ y: 2, x: 2 }}
                                            className="inline-flex items-center gap-2 px-5 py-2.5 text-white font-bold font-mono-label neo-border uppercase tracking-wider cursor-pointer"
                                            style={{ backgroundColor: '#9c48ea', boxShadow: '4px 4px 0px 0px #1A1A1A' }}
                                        >
                                            <Upload className="w-4 h-4" />
                                            Upload for Shorts
                                        </motion.div>
                                    </Link>
                                    <Link href="/dashboard">
                                        <motion.div
                                            whileHover={{ y: -2, x: -2 }}
                                            whileTap={{ y: 2, x: 2 }}
                                            className="inline-flex items-center gap-2 px-5 py-2.5 text-white font-bold font-mono-label neo-border uppercase tracking-wider cursor-pointer"
                                            style={{ backgroundColor: '#ba061b', boxShadow: '4px 4px 0px 0px #1A1A1A' }}
                                        >
                                            <LayoutDashboard className="w-4 h-4" />
                                            Go to Dashboard
                                        </motion.div>
                                    </Link>
                                </div>
                            </div>
                        )}
                        {/* Generating placeholder cards for in-flight jobs */}
                        {!loadingSources && showGeneratingBanner && (
                            <div className="space-y-3 mb-3">
                                {/* Jobs triggered from HistoryTable (have job_id + filename) */}
                                {pendingJobsList
                                    .filter(j => !sources.some(s => s.source_job_id === j.job_id))
                                    .map(j => (
                                        <GeneratingCard key={j.job_id} filename={j.filename} />
                                    ))
                                }
                                {/* Uploads from /shorts-upload (no job_id yet, just count) */}
                                {Array.from({ length: pendingUploadCount }).map((_, i) => (
                                    <GeneratingCard key={`upload-${i}`} filename="Uploaded video" />
                                ))}
                            </div>
                        )}

                        {!loadingSources && sources.length > 0 && (
                            <div className="space-y-3">
                                {sources.map(source => (
                                    <SourceCard
                                        key={source.source_job_id}
                                        source={source}
                                        pending={pendingJobIds.has(source.source_job_id)}
                                        onSelect={() => handleSelectSource(source)}
                                    />
                                ))}
                            </div>
                        )}
                    </div>
                )}

                {/* Clip list view */}
                {selectedSource && (
                    <div>
                        {loadingClips && (
                            <div className="flex items-center gap-3 py-12 justify-center">
                                <Loader2 className="w-5 h-5 animate-spin text-[#8127cf]" />
                                <span className="font-mono-label text-[#5c403d]">Loading clips...</span>
                            </div>
                        )}
                        {clipsError && (
                            <div className="flex items-center gap-3 p-4 neo-border text-white mb-4"
                                style={{ backgroundColor: '#FF2D78' }}>
                                <AlertCircle className="w-4 h-4" />
                                <span className="font-mono-label text-sm">{clipsError}</span>
                            </div>
                        )}
                        {!loadingClips && !clipsError && clips.length === 0 && (
                            <div className="text-center py-12">
                                <p className="font-mono-label text-[#5c403d]">
                                    No clips yet — generation may still be running.
                                </p>
                                <motion.button
                                    onClick={() => fetchClips(selectedSource.source_job_id)}
                                    whileHover={{ y: -2 }}
                                    className="mt-4 px-4 py-2 font-mono-label neo-border bg-white hover:bg-[#eee7df] transition-all text-[#1A1A1A] text-sm"
                                    style={{ boxShadow: '2px 2px 0px 0px #1A1A1A' }}
                                >
                                    Refresh
                                </motion.button>
                            </div>
                        )}
                        {!loadingClips && clips.length > 0 && (
                            <div className="space-y-3">
                                {clips.map(clip => (
                                    <ClipCard
                                        key={clip.short_id}
                                        clip={clip}
                                        onDelete={handleDeleteClip}
                                    />
                                ))}
                            </div>
                        )}
                    </div>
                )}
            </main>
        </div>
    );
}
