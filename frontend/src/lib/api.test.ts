import { AxiosError, AxiosHeaders } from 'axios';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, authHeaders, errorMessage, pollJob } from './api';
import type { LocalizationJob } from '@/types';

function axiosError(status: number | null, data?: unknown): AxiosError {
    const config = { headers: new AxiosHeaders() };
    const response = status === null ? undefined : { status, data, statusText: '', headers: {}, config };
    return new AxiosError('request failed', 'ERR', config, null, response);
}

const job = (status: LocalizationJob['status']): LocalizationJob => ({
    job_id: 'j1', status, progress: 0, message: '', input_file: '', target_language: 'hindi',
});

afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
});

describe('errorMessage', () => {
    it('prefers the API detail', () => {
        expect(errorMessage(axiosError(403, { detail: 'This file does not belong to you.' })))
            .toBe('This file does not belong to you.');
    });

    it('reads FastAPI validation errors', () => {
        expect(errorMessage(axiosError(422, { detail: [{ msg: 'Input should be hindi or tamil' }] })))
            .toBe('Input should be hindi or tamil');
    });

    it('explains auth and network failures', () => {
        expect(errorMessage(axiosError(401, {}))).toBe('Please sign in again.');
        expect(errorMessage(axiosError(null))).toMatch(/Could not reach the server/);
        expect(errorMessage(new Error('boom'))).toBe('boom');
        expect(errorMessage('weird', 'fallback')).toBe('fallback');
    });
});

describe('authHeaders', () => {
    it('adds a bearer token only when present', () => {
        expect(authHeaders('abc')).toEqual({ Authorization: 'Bearer abc' });
        expect(authHeaders(null)).toEqual({});
    });
});

describe('pollJob', () => {
    it('polls until the job completes, sending the token', async () => {
        vi.useFakeTimers();
        const get = vi.spyOn(api, 'get')
            .mockResolvedValueOnce({ data: job('analyzing') })
            .mockResolvedValueOnce({ data: job('complete') });
        const updates: string[] = [];
        pollJob('j1', async () => 'tok', (j) => updates.push(j.status), () => {}, 1000);

        await vi.advanceTimersByTimeAsync(1000);
        await vi.advanceTimersByTimeAsync(1000);
        await vi.advanceTimersByTimeAsync(5000);

        expect(updates).toEqual(['analyzing', 'complete']);
        expect(get).toHaveBeenCalledTimes(2);
        expect(get.mock.calls[0][1]).toEqual({ headers: { Authorization: 'Bearer tok' } });
    });

    it('keeps polling through network blips', async () => {
        vi.useFakeTimers();
        vi.spyOn(console, 'warn').mockImplementation(() => {});
        vi.spyOn(api, 'get')
            .mockRejectedValueOnce(axiosError(null))
            .mockResolvedValueOnce({ data: job('failed') });
        const updates: string[] = [];
        pollJob('j1', async () => 'tok', (j) => updates.push(j.status), () => {}, 1000);
        await vi.advanceTimersByTimeAsync(3000);
        expect(updates).toEqual(['failed']);
    });

    it('stops and reports when the job is gone', async () => {
        vi.useFakeTimers();
        const get = vi.spyOn(api, 'get').mockRejectedValue(axiosError(404, { detail: 'Job not found' }));
        const errors: string[] = [];
        pollJob('j1', async () => 'tok', () => {}, (m) => errors.push(m), 1000);
        await vi.advanceTimersByTimeAsync(5000);
        expect(errors).toEqual(['Job not found']);
        expect(get).toHaveBeenCalledTimes(1);
    });

    it('can be cancelled', async () => {
        vi.useFakeTimers();
        const get = vi.spyOn(api, 'get').mockResolvedValue({ data: job('analyzing') });
        const stop = pollJob('j1', async () => 'tok', () => {}, () => {}, 1000);
        stop();
        await vi.advanceTimersByTimeAsync(5000);
        expect(get).not.toHaveBeenCalled();
    });
});
