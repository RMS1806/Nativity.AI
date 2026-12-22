import type { Language } from '@/types';

/** Supported target languages (mirrors backend config.LANGUAGES). */
export const LANGUAGES: Language[] = [
    { code: 'hindi', name: 'Hindi', native: 'हिन्दी' },
    { code: 'tamil', name: 'Tamil', native: 'தமிழ்' },
    { code: 'bengali', name: 'Bengali', native: 'বাংলা' },
    { code: 'telugu', name: 'Telugu', native: 'తెలుగు' },
    { code: 'marathi', name: 'Marathi', native: 'मराठी' },
];

export function languageName(code?: string | null): string {
    if (!code) return '';
    return LANGUAGES.find((l) => l.code === code)?.name ?? code.charAt(0).toUpperCase() + code.slice(1);
}
