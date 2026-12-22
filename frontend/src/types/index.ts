export type JobStatus =
    | 'pending'
    | 'analyzing'
    | 'generating_audio'
    | 'stitching'
    | 'review'
    | 'complete'
    | 'failed';

export type JobType = 'localization' | 'audio_dub' | 'raw_upload';

export interface Language {
    code: string;
    name: string;
    native: string;
}

export interface Segment {
    id?: number;
    start_time: string;
    end_time: string;
    speaker?: string;
    original_text?: string;
    translated_text?: string;
}

export interface CulturalInsight {
    timestamp?: string;
    type?: string;
    context?: string;
    adaptation?: string;
    reasoning?: string;
}

export interface CulturalReport {
    idioms_adapted?: number;
    localization_quality_score?: number;
    notes?: string;
}

export interface JobResults {
    output_url?: string | null;
    whatsapp_url?: string | null;
    /** A WhatsApp copy being made on request, or the last attempt failed. */
    whatsapp_status?: 'processing' | 'failed' | null;
    dub_audio_url?: string | null;
    subtitle_url?: string | null;
    file_size_mb?: number | null;
    segments_count?: number | null;
    words_localized?: number | null;
    is_audio_only?: boolean;
    cultural_report?: CulturalReport;
    cultural_analysis?: CulturalInsight[];
    segments?: Segment[];
}

export interface LocalizationJob {
    job_id: string;
    status: JobStatus;
    progress: number;
    message: string;
    input_file: string;
    title?: string | null;
    target_language: string;
    job_type?: JobType;
    error?: string | null;
    created_at?: string;
    input_url?: string | null;
    results?: JobResults;
    /** Present while the job waits for the creator to check the script. */
    review?: { segments: Segment[]; source_language?: string | null; source_unsure?: boolean };
}

export interface LocalizationResponse {
    job_id: string;
    /** One job per target language when several were picked. */
    job_ids?: string[];
    status: string;
    message: string;
}

export interface UploadResponse {
    upload_url: string;
    file_key: string;
    expires_in: number;
}

export interface Project {
    job_id: string;
    job_type: JobType;
    target_language: string;
    input_file: string;
    title?: string | null;
    status: JobStatus;
    message?: string | null;
    error_message?: string | null;
    created_at: string;
    input_url?: string | null;
    output_url?: string | null;
    dub_audio_url?: string | null;
    subtitle_url?: string | null;
    whatsapp_url?: string | null;
    file_size_mb?: number | null;
    segments_count?: number | null;
    words_localized?: number | null;
}

export interface HistoryResponse {
    videos: Project[];
    count: number;
    stats: { total_projects: number; languages_used: number; words_localized: number };
}

export interface ShortsSource {
    source_job_id: string;
    input_file: string | null;
    display_name?: string | null;
    target_language: string | null;
    shorts_count: number;
    last_created_at: string;
}

/** Shorts being cut from a video, or a run that failed (until retried or dismissed). */
export interface ShortsRun {
    run_id: string;
    source_job_id: string;
    source_title: string;
    status: JobStatus;
    progress: number;
    message: string;
    error?: string | null;
    created_at: string;
}

export interface ShortClip {
    short_id: string;
    source_job_id: string;
    title: string;
    start_time_s: number | string;
    end_time_s: number | string;
    s3_key: string;
    clip_url?: string | null;
    description?: string | null;
    created_at: string;
}

export interface YouTubeMetadata {
    title: string;
    description: string;
    tags?: string[];
}
