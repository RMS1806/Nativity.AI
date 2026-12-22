import { describe, expect, it } from 'vitest';
import { jsonToSrt, secondsToSrtTime, timeToSeconds } from './srt-utils';

describe('timeToSeconds', () => {
    it('parses MM:SS, HH:MM:SS and fractional seconds', () => {
        expect(timeToSeconds('01:05')).toBe(65);
        expect(timeToSeconds('01:05.50')).toBe(65.5);      // chunked analysis emits fractions
        expect(timeToSeconds('1:00:02.25')).toBe(3602.25);
        expect(timeToSeconds(12.5)).toBe(12.5);
        expect(timeToSeconds('nonsense')).toBe(0);
    });
});

describe('secondsToSrtTime', () => {
    it('formats with milliseconds', () => {
        expect(secondsToSrtTime(65.5)).toBe('00:01:05,500');
        expect(secondsToSrtTime(3602.25)).toBe('01:00:02,250');
    });

    it('never prints 1000 milliseconds', () => {
        expect(secondsToSrtTime(1.9996)).toBe('00:00:02,000');
    });
});

describe('jsonToSrt', () => {
    it('builds numbered cues from translated text', () => {
        const srt = jsonToSrt([
            { start_time: '00:01', end_time: '00:03.5', translated_text: 'नमस्ते' },
            { start_time: '00:04', end_time: '00:05', original_text: 'fallback' },
        ]);
        expect(srt).toBe('1\n00:00:01,000 --> 00:00:03,500\nनमस्ते\n\n2\n00:00:04,000 --> 00:00:05,000\nfallback\n');
    });

    it('returns an empty string for no segments', () => {
        expect(jsonToSrt([])).toBe('');
    });
});
