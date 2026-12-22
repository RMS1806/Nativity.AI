import axios, { AxiosError } from 'axios';
import type {
    CulturalInsight, CulturalReport, HistoryResponse, Language, LocalizationJob,
    LocalizationResponse, Segment, ShortClip, ShortsRun, ShortsSource, UploadResponse, YouTubeMetadata,
} from '@/types';

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

export const api = axios.create({
    baseURL: API_BASE_URL,
    headers: { 'Content-Type': 'application/json' },
});

/** Bearer header for a Clerk session token. */
export function authHeaders(token?: string | null): Record<string, string> {
    return token ? { Authorization: `Bearer ${token}` } : {};
}

/** The most useful message in an API or network error. */
export function errorMessage(err: unknown, fallback = 'Something went wrong'): string {
    if (axios.isAxiosError(err)) {
        const e = err as AxiosError<{ detail?: unknown }>;
        const detail = e.response?.data?.detail;
        if (typeof detail === 'string') return detail;
        if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
        if (e.response?.status === 401) return 'Please sign in again.';
        if (!e.response) return 'Could not reach the server. Check your connection and try again.';
    }
    if (err instanceof Error && err.message) return err.message;
    return fallback;
}

export async function getUploadUrl(fileName: string, contentType: string, token: string): Promise<UploadResponse> {
    const { data } = await api.post<UploadResponse>(
        '/api/video/upload-url',
        { file_name: fileName, content_type: contentType || 'video/mp4' },
        { headers: authHeaders(token) },
    );
    return data;
}

/** PUT the file straight to R2 through the presigned URL. */
export async function uploadToStorage(uploadUrl: string, file: File, onProgress?: (percent: number) => void): Promise<void> {
    await axios.put(uploadUrl, file, {
        headers: { 'Content-Type': file.type || 'video/mp4' },
        onUploadProgress: (e) => {
            if (e.total && onProgress) onProgress(Math.round((e.loaded * 100) / e.total));
        },
    });
}

/** Get a presigned URL, upload the file, and return its storage key. */
export async function uploadVideo(file: File, token: string, onProgress?: (percent: number) => void): Promise<string> {
    const { upload_url, file_key } = await getUploadUrl(file.name, file.type, token);
    await uploadToStorage(upload_url, file, onProgress);
    return file_key;
}

/**
 * Start a dub. targetLanguage may be a list: one project per language, all
 * from the same upload. sourceLanguage: the language spoken, if known
 * (otherwise it is detected).
 */
export async function startLocalization(fileKey: string, targetLanguage: string | string[], token: string,
                                        audioOnly = false, review = false,
                                        sourceLanguage?: string): Promise<LocalizationResponse> {
    const targets = Array.isArray(targetLanguage)
        ? { target_language: targetLanguage[0], target_languages: targetLanguage }
        : { target_language: targetLanguage };
    const { data } = await api.post<LocalizationResponse>(
        audioOnly ? '/api/video/localize-audio' : '/api/video/localize',
        { file_key: fileKey, ...targets, review, source_language: sourceLanguage || undefined },
        { headers: authHeaders(token) },
    );
    return data;
}

export async function getJobStatus(jobId: string, token: string): Promise<LocalizationJob> {
    const { data } = await api.get<LocalizationJob>(`/api/video/job/${jobId}`, { headers: authHeaders(token) });
    return data;
}

export async function getLanguages(): Promise<Language[]> {
    const { data } = await api.get<{ languages: Language[] }>('/api/video/languages');
    return data.languages;
}

export type TokenGetter = () => Promise<string | null>;

async function bearer(getToken: TokenGetter) {
    const token = await getToken();
    if (!token) throw new Error('Please sign in again.');
    return authHeaders(token);
}

export async function getHistory(getToken: TokenGetter): Promise<HistoryResponse> {
    const { data } = await api.get<HistoryResponse>('/api/video/history', { headers: await bearer(getToken) });
    return data;
}

export async function getJob(jobId: string, getToken: TokenGetter): Promise<LocalizationJob> {
    return getJobStatus(jobId, (await getToken()) ?? '');
}

export async function renameProject(jobId: string, name: string, getToken: TokenGetter): Promise<{ title: string | null }> {
    const { data } = await api.patch<{ title: string | null }>(`/api/video/${jobId}`, { name }, { headers: await bearer(getToken) });
    return data;
}

/** Voices a script the creator has checked. lines: only the edited ones. */
export async function approveScript(jobId: string, lines: { index: number; translated_text: string }[],
                                    getToken: TokenGetter): Promise<void> {
    await api.post(`/api/video/${jobId}/approve`, { lines }, { headers: await bearer(getToken) });
}

/** The video is in another language than was heard: listen again in that one. */
export async function reanalyze(jobId: string, sourceLanguage: string, getToken: TokenGetter): Promise<void> {
    await api.post(`/api/video/${jobId}/reanalyze`, { source_language: sourceLanguage }, { headers: await bearer(getToken) });
}

/** Starts a failed dub again from the same upload. Returns the new job's id. */
export async function retryProject(jobId: string, getToken: TokenGetter): Promise<{ job_id: string }> {
    const { data } = await api.post(`/api/video/${jobId}/retry`, {}, { headers: await bearer(getToken) });
    return data;
}

/** Starts a WhatsApp-sized copy of a finished dub. Poll the job for whatsapp_url. */
export async function makeWhatsAppCopy(jobId: string, getToken: TokenGetter): Promise<{ status: 'processing' | 'ready'; whatsapp_url?: string }> {
    const { data } = await api.post(`/api/video/${jobId}/whatsapp`, {}, { headers: await bearer(getToken) });
    return data;
}

export async function deleteProject(jobId: string, getToken: TokenGetter): Promise<void> {
    await api.delete(`/api/video/${jobId}`, { headers: await bearer(getToken) });
}

export async function getAnalysis(jobId: string, getToken: TokenGetter) {
    const { data } = await api.get<{ segments: Segment[]; cultural_analysis: CulturalInsight[]; cultural_report: CulturalReport }>(
        `/api/video/job/${jobId}/analysis`, { headers: await bearer(getToken) },
    );
    return data;
}

export async function generateMetadata(jobId: string, getToken: TokenGetter): Promise<YouTubeMetadata> {
    const { data } = await api.post<YouTubeMetadata>('/api/video/metadata', { job_id: jobId }, { headers: await bearer(getToken) });
    return data;
}

export async function generateShorts(sourceJobId: string, getToken: TokenGetter, targetCount = 5) {
    await api.post('/api/shorts/generate', { source_job_id: sourceJobId, target_count: targetCount },
        { headers: await bearer(getToken) });
}

export async function getShortsSources(getToken: TokenGetter): Promise<ShortsSource[]> {
    const { data } = await api.get<{ sources: ShortsSource[] }>('/api/shorts/sources', { headers: await bearer(getToken) });
    return data.sources;
}

export async function getShorts(sourceJobId: string, getToken: TokenGetter): Promise<ShortClip[]> {
    const { data } = await api.get<{ shorts: ShortClip[] }>(`/api/shorts/source/${sourceJobId}`, { headers: await bearer(getToken) });
    return data.shorts;
}

export async function getShortsRuns(getToken: TokenGetter): Promise<ShortsRun[]> {
    const { data } = await api.get<{ runs: ShortsRun[] }>('/api/shorts/runs', { headers: await bearer(getToken) });
    return data.runs;
}

export async function retryShortsRun(runId: string, getToken: TokenGetter): Promise<{ run_id: string; source_job_id: string }> {
    const { data } = await api.post(`/api/shorts/runs/${runId}/retry`, {}, { headers: await bearer(getToken) });
    return data;
}

export async function dismissShortsRun(runId: string, getToken: TokenGetter): Promise<void> {
    await api.delete(`/api/shorts/runs/${runId}`, { headers: await bearer(getToken) });
}

export async function renameShort(shortId: string, title: string, getToken: TokenGetter): Promise<{ title: string }> {
    const { data } = await api.patch<{ title: string }>(`/api/shorts/${shortId}`, { title }, { headers: await bearer(getToken) });
    return data;
}

export async function deleteShort(shortId: string, getToken: TokenGetter): Promise<void> {
    await api.delete(`/api/shorts/${shortId}`, { headers: await bearer(getToken) });
}

export async function startShortsFromUpload(fileKey: string, token: string, targetCount = 5) {
    const { data } = await api.post(
        '/api/shorts/generate-from-upload',
        { file_key: fileKey, target_count: targetCount },
        { headers: authHeaders(token) },
    );
    return data as { source_job_id: string };
}

/**
 * Poll a job every intervalMs until it completes or fails. Network blips are
 * retried; a 404 (job gone) stops polling. Returns a function that stops it.
 */
export function pollJob(
    jobId: string,
    getToken: () => Promise<string | null>,
    onUpdate: (job: LocalizationJob) => void,
    onError: (message: string) => void,
    intervalMs = 3000,
): () => void {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const tick = async () => {
        if (stopped) return;
        try {
            const token = await getToken();
            if (!token) throw new Error('Please sign in again.');
            const job = await getJobStatus(jobId, token);
            if (stopped) return;
            onUpdate(job);
            if (job.status === 'complete' || job.status === 'failed') return;
        } catch (err) {
            if (axios.isAxiosError(err) && (err.response?.status === 404 || err.response?.status === 401)) {
                onError(errorMessage(err));
                return;
            }
            console.warn('Job poll failed, retrying', err);
        }
        timer = setTimeout(tick, intervalMs);
    };

    timer = setTimeout(tick, intervalMs);
    return () => {
        stopped = true;
        if (timer) clearTimeout(timer);
    };
}
