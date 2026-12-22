/**
 * SRT Subtitle Utilities
 * Converts Gemini JSON segments to standard SRT subtitle format
 */

export interface Segment {
    id?: number;
    start_time: string | number;
    end_time: string | number;
    translated_text?: string;
    original_text?: string;
}

/**
 * Convert time string (MM:SS or HH:MM:SS) to seconds
 */
function timeToSeconds(time: string | number): number {
    if (typeof time === 'number') return time;
    const parts = String(time).trim().split(':').map(p => parseFloat(p));
    if (parts.some(Number.isNaN)) return 0;
    if (parts.length === 1) return parts[0];
    if (parts.length === 2) return parts[0] * 60 + parts[1];          // MM:SS(.ss)
    if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
    return 0;
}

/**
 * Convert seconds to SRT timestamp format (HH:MM:SS,mmm)
 */
export function secondsToSrtTime(seconds: number): string {
    const totalMs = Math.max(0, Math.round(seconds * 1000));
    const hours = Math.floor(totalMs / 3_600_000);
    const minutes = Math.floor((totalMs % 3_600_000) / 60_000);
    const secs = Math.floor((totalMs % 60_000) / 1000);
    const ms = totalMs % 1000;
    const pad = (n: number, w = 2) => String(n).padStart(w, '0');
    return `${pad(hours)}:${pad(minutes)}:${pad(secs)},${pad(ms, 3)}`;
}

export { timeToSeconds };

/**
 * Convert Gemini JSON segments to SRT subtitle format
 * 
 * @param segments - Array of segments from Gemini analysis
 * @returns SRT formatted string
 * 
 * @example
 * const srt = jsonToSrt(segments);
 * // Output:
 * // 1
 * // 00:00:01,000 --> 00:00:04,000
 * // नमस्ते, यह पहला सबटाइटल है
 * //
 * // 2
 * // 00:00:05,000 --> 00:00:08,000
 * // यह दूसरा सबटाइटल है
 */
export function jsonToSrt(segments: Segment[]): string {
    if (!segments || segments.length === 0) {
        return '';
    }

    return segments
        .map((seg, index) => {
            const startSeconds = timeToSeconds(seg.start_time);
            const endSeconds = timeToSeconds(seg.end_time);
            const text = seg.translated_text || seg.original_text || '';

            // SRT format: index, timestamp line, text, blank line
            return `${index + 1}\n${secondsToSrtTime(startSeconds)} --> ${secondsToSrtTime(endSeconds)}\n${text}\n`;
        })
        .join('\n');
}

/**
 * Trigger a browser download of SRT content
 * 
 * @param segments - Array of segments from Gemini analysis
 * @param fileName - Base filename (without extension)
 */
export function downloadSrt(segments: Segment[], fileName: string): void {
    const srtContent = jsonToSrt(segments);

    if (!srtContent) {
        console.warn('No segments to convert to SRT');
        return;
    }

    // Create blob and download
    const blob = new Blob([srtContent], { type: 'text/srt;charset=utf-8' });
    const url = URL.createObjectURL(blob);

    const link = document.createElement('a');
    link.href = url;
    link.download = fileName.replace(/\.[^/.]+$/, '') + '.srt';

    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    // Cleanup
    URL.revokeObjectURL(url);
}
