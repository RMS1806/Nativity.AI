'use client';

import { useAuth } from '@clerk/nextjs';
import axios, { AxiosInstance, InternalAxiosRequestConfig } from 'axios';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { API_BASE_URL } from './api';

/**
 * Axios instance that attaches a fresh Clerk session token to every request.
 * Non-2xx responses resolve (they don't throw), so callers check `response.status`.
 */
export function useAuthenticatedApi(): AxiosInstance {
    const { getToken } = useAuth();

    return useMemo(() => {
        const instance = axios.create({
            baseURL: API_BASE_URL,
            headers: { 'Content-Type': 'application/json' },
            validateStatus: (status) => status >= 200 && status < 600,
        });
        instance.interceptors.request.use(async (config: InternalAxiosRequestConfig) => {
            try {
                const token = await getToken();
                if (token) config.headers.Authorization = `Bearer ${token}`;
            } catch (error) {
                console.error('Failed to get auth token:', error);
            }
            return config;
        });
        return instance;
    }, [getToken]);
}

/**
 * Video history item from the backend
 */
export interface HistoryVideo {
    job_id: string;
    job_type: 'localization' | 'audio_dub' | string;
    target_language: string;
    input_file: string;
    status: string;
    created_at: string;
    output_url?: string | null;
    dub_audio_url?: string | null;
    input_url?: string | null;
    subtitle_url?: string | null;
    whatsapp_url?: string | null;
    file_size_mb?: number | null;
    segments_count?: number;
    words_localized?: number;
    message?: string;
    error_message?: string | null;
    cultural_report?: {
        idioms_adapted?: number;
        cultural_notes?: string[];
    };
}

export interface ShortClip {
    short_id: string;
    source_job_id: string;
    user_id: string;
    title: string;
    start_time_s: number;
    end_time_s: number;
    s3_key?: string;
    clip_url?: string;
    status: string;
    description?: string;
    created_at: string;
}

export interface ShortsSource {
    source_job_id: string;
    input_file: string;
    target_language: string;
    shorts_count: number;
    last_created_at: string;
}

export interface DashboardStats {
    total_projects: number;
    languages_used: number;
    words_localized: number;
}

export interface HistoryResponse {
    success: boolean;
    videos: HistoryVideo[];
    count: number;
    stats?: DashboardStats;
}

/**
 * Hook to fetch user's video history
 * Returns loading state, error, data, and refetch function
 */
export function useHistory() {
    const api = useAuthenticatedApi();
    const { isSignedIn } = useAuth();
    const [data, setData] = useState<HistoryResponse | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const fetchHistory = useCallback(async () => {
        if (!isSignedIn) {
            setData(null);
            return;
        }

        setLoading(true);
        setError(null);

        try {
            const response = await api.get('/api/video/history');
            if (response.status === 200) {
                setData(response.data);
            } else if (response.status === 401) {
                setError('Please sign in to view history');
            } else {
                setError(response.data?.detail || 'Failed to fetch history');
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to fetch history');
        } finally {
            setLoading(false);
        }
    }, [api, isSignedIn]);

    // Fetch on mount and when auth changes
    useEffect(() => {
        fetchHistory();
    }, [fetchHistory]);

    return { data, loading, error, refetch: fetchHistory };
}
