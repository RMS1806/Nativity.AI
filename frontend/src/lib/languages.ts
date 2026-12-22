import type { Language } from '@/types';

/** Supported target languages (mirrors backend config.LANGUAGES). */
export const LANGUAGES: Language[] = [
    { code: 'hindi', name: 'Hindi', native: 'हिन्दी' },
    { code: 'tamil', name: 'Tamil', native: 'தமிழ்' },
    { code: 'bengali', name: 'Bengali', native: 'বাংলা' },
    { code: 'telugu', name: 'Telugu', native: 'తెలుగు' },
    { code: 'marathi', name: 'Marathi', native: 'मराठी' },
    { code: 'gujarati', name: 'Gujarati', native: 'ગુજરાતી' },
    { code: 'kannada', name: 'Kannada', native: 'ಕನ್ನಡ' },
    { code: 'malayalam', name: 'Malayalam', native: 'മലയാളം' },
    { code: 'urdu', name: 'Urdu', native: 'اردو' },
];

/** Languages a video may be spoken in, for "the video is in...". Others are detected too. */
export const SOURCE_LANGUAGES: { code: string; name: string }[] = [
    { code: 'english', name: 'English' },
    ...LANGUAGES.map(({ code, name }) => ({ code, name })),
];

export function languageName(code?: string | null): string {
    if (!code) return '';
    return LANGUAGES.find((l) => l.code === code)?.name ?? code.charAt(0).toUpperCase() + code.slice(1);
}
