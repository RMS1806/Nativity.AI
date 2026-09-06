'use client';

import { useState, useCallback, useRef } from 'react';
import { useAuth, UserButton } from '@clerk/nextjs';
import { motion } from 'framer-motion';
import {
    Scissors, Home, LayoutDashboard, Music, Upload,
    CheckCircle, AlertCircle, Loader2, ArrowLeft,
} from 'lucide-react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import axios from 'axios';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

type Phase = 'idle' | 'uploading' | 'starting' | 'done' | 'error';

const PENDING_KEY = 'nativity_pending_shorts';

function savePending(fileKey: string, filename: string) {
    try {
        const raw = localStorage.getItem(PENDING_KEY);
        const list: { fileKey: string; filename: string; ts: number }[] = raw ? JSON.parse(raw) : [];
        list.push({ fileKey, filename, ts: Date.now() });
        localStorage.setItem(PENDING_KEY, JSON.stringify(list));
    } catch { /* ignore */ }
}

export default function ShortsUploadPage() {
    const { getToken } = useAuth();
    const router = useRouter();
    const [phase, setPhase] = useState<Phase>('idle');
    const [uploadProgress, setUploadProgress] = useState(0);
    const [errorMsg, setErrorMsg] = useState('');
    const [targetCount] = useState(5);
    const fileInputRef = useRef<HTMLInputElement>(null);

    const handleFile = useCallback(async (file: File) => {
        if (!file.type.startsWith('video/')) {
            setErrorMsg('Please select a video file.');
            setPhase('error');
            return;
        }

        setPhase('uploading');
        setUploadProgress(0);
        setErrorMsg('');

        try {
            const token = await getToken();

            const urlRes = await axios.post(`${API_BASE}/api/video/upload-url`, {
                file_name: file.name,
                content_type: file.type,
            });
            const { upload_url, file_key } = urlRes.data;

            await axios.put(upload_url, file, {
                headers: { 'Content-Type': file.type },
                onUploadProgress: (e) => {
                    if (e.total) setUploadProgress(Math.round((e.loaded / e.total) * 100));
                },
            });

            setUploadProgress(100);
            setPhase('starting');

            await axios.post(
                `${API_BASE}/api/shorts/generate-from-upload`,
                { file_key, target_count: targetCount },
                { headers: { Authorization: `Bearer ${token}` } }
            );

            // Track pending generation so the shorts page can show a banner
            savePending(file_key, file.name);

            setPhase('done');
            setTimeout(() => router.push('/shorts'), 1500);

        } catch (e: any) {
            console.error(e);
            setErrorMsg(e?.response?.data?.detail || e?.message || 'Something went wrong');
            setPhase('error');
        }
    }, [getToken, targetCount, router]);

    const onDrop = useCallback(
        (e: React.DragEvent) => {
            e.preventDefault();
            const file = e.dataTransfer.files[0];
            if (file) handleFile(file);
        },
        [handleFile]
    );

    const onInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (file) handleFile(file);
    };

    const reset = () => {
        setPhase('idle');
        setErrorMsg('');
        setUploadProgress(0);
        if (fileInputRef.current) fileInputRef.current.value = '';
    };

    return (
        <div className="min-h-screen flex" style={{ backgroundColor: '#f4ede5' }}>
            {/* Sidebar */}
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
                    <Link
                        href="/shorts"
                        className="flex items-center gap-3 px-4 py-3 font-mono-label text-[#1A1A1A] hover:bg-[#eee7df] hover:translate-x-1 transition-all"
                    >
                        <Scissors className="w-5 h-5" />
                        Shorts
                    </Link>
                    <div
                        className="flex items-center gap-3 px-4 py-3 font-mono-label text-white neo-border"
                        style={{ backgroundColor: '#9c48ea', boxShadow: '4px 4px 0px 0px #1A1A1A' }}
                    >
                        <Upload className="w-5 h-5" />
                        Shorts Upload
                    </div>
                </nav>
                <div className="mt-auto pt-4" style={{ borderTop: '3px solid #1A1A1A' }}>
                    <UserButton afterSignOutUrl="/" />
                </div>
            </aside>

            {/* Main */}
            <main className="flex-1 p-6 lg:p-10 max-w-2xl mx-auto">
                <motion.div
                    initial={{ opacity: 0, y: -16 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="mb-8"
                >
                    <div className="flex items-center gap-3 mb-2">
                        <div className="p-2 neo-border" style={{ backgroundColor: '#9c48ea' }}>
                            <Scissors className="w-6 h-6 text-white" />
                        </div>
                        <h2 className="text-2xl font-bold font-headline text-[#1A1A1A]">Generate Shorts</h2>
                    </div>
                    <p className="font-mono-label text-[#5c403d] text-sm">
                        Upload any raw video — we extract the best highlights as short clips.
                        No localization required.
                    </p>
                </motion.div>

                {/* Upload Zone */}
                {phase === 'idle' && (
                    <motion.div
                        initial={{ opacity: 0, y: 12 }}
                        animate={{ opacity: 1, y: 0 }}
                        onDrop={onDrop}
                        onDragOver={(e) => e.preventDefault()}
                        onClick={() => fileInputRef.current?.click()}
                        className="cursor-pointer neo-border neo-shadow p-12 flex flex-col items-center gap-4 bg-white hover:bg-[#eee7df] transition-all"
                    >
                        <Scissors className="w-10 h-10 text-[#5c403d]" />
                        <p className="font-mono-label text-[#1A1A1A] text-center">
                            Drag &amp; drop a video, or <span className="underline">browse</span>
                        </p>
                        <p className="font-mono-label text-xs text-[#5c403d]">
                            MP4, MOV, MKV, AVI — any length
                        </p>
                        <input
                            ref={fileInputRef}
                            type="file"
                            accept="video/*"
                            className="hidden"
                            onChange={onInputChange}
                        />
                    </motion.div>
                )}

                {/* Uploading */}
                {phase === 'uploading' && (
                    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                        className="neo-border neo-shadow p-8 bg-white"
                    >
                        <p className="font-mono-label text-[#1A1A1A] mb-4">Uploading video…</p>
                        <div className="w-full neo-border h-4 bg-[#eee7df] overflow-hidden">
                            <div
                                className="h-full transition-all"
                                style={{ width: `${uploadProgress}%`, backgroundColor: '#9c48ea' }}
                            />
                        </div>
                        <p className="font-mono-label text-xs text-[#5c403d] mt-2 text-right">
                            {uploadProgress}%
                        </p>
                    </motion.div>
                )}

                {/* Starting */}
                {phase === 'starting' && (
                    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                        className="neo-border neo-shadow p-8 bg-white flex items-center gap-3"
                    >
                        <Loader2 className="w-5 h-5 animate-spin text-[#9c48ea]" />
                        <p className="font-mono-label text-[#1A1A1A]">Starting shorts generation…</p>
                    </motion.div>
                )}

                {/* Done */}
                {phase === 'done' && (
                    <motion.div
                        initial={{ opacity: 0, y: 12 }}
                        animate={{ opacity: 1, y: 0 }}
                        className="neo-border neo-shadow p-8 bg-white"
                    >
                        <div className="flex items-center gap-3 mb-4">
                            <CheckCircle className="w-6 h-6 text-green-600" />
                            <p className="font-headline text-xl font-bold text-[#1A1A1A]">Generating!</p>
                        </div>
                        <p className="font-mono-label text-sm text-[#5c403d]">
                            Clips are being extracted in the background. Redirecting to Shorts…
                        </p>
                    </motion.div>
                )}

                {/* Error */}
                {phase === 'error' && (
                    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                        className="neo-border neo-shadow p-8 bg-white"
                    >
                        <div className="flex items-center gap-3 mb-4">
                            <AlertCircle className="w-6 h-6 text-red-600" />
                            <p className="font-headline text-lg font-bold text-[#1A1A1A]">Something went wrong</p>
                        </div>
                        <p className="font-mono-label text-sm text-[#5c403d] mb-6">{errorMsg}</p>
                        <button
                            onClick={reset}
                            className="flex items-center gap-2 py-3 px-6 font-mono-label neo-border bg-white hover:bg-[#eee7df] transition-all"
                        >
                            <ArrowLeft className="w-4 h-4" />
                            Try Again
                        </button>
                    </motion.div>
                )}
            </main>
        </div>
    );
}
