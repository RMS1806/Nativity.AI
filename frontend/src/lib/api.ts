import axios, { AxiosError } from 'axios';
import { Language, LocalizationJob, LocalizationResponse, UploadResponse } from '@/types';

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

export async function startLocalization(fileKey: string, targetLanguage: string, token: string,
                                        audioOnly = false): Promise<LocalizationResponse> {
    const { data } = await api.post<LocalizationResponse>(
        audioOnly ? '/api/video/localize-audio' : '/api/video/localize',
        { file_key: fileKey, target_language: targetLanguage },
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
