import Link from 'next/link';
import { SignedIn, SignedOut, SignInButton, SignUpButton } from '@clerk/nextjs';
import {
    ArrowRight, AudioLines, Captions, Check, Clapperboard, Download, MessageCircle, Scissors, Type,
} from 'lucide-react';
import { buttonClass } from '@/components/ui';
import { Logo } from '@/components/logo';

/* ── Product frame: the finished-project screen, built in HTML ────────── */

const SCRIPT = [
    { t: '0:01', en: 'Hi everyone, welcome back to my kitchen.', hi: 'नमस्ते दोस्तों, मेरे किचन में आपका स्वागत है।' },
    { t: '0:06', en: 'Today’s recipe is a piece of cake, trust me.', hi: 'आज की रेसिपी बाएं हाथ का खेल है, मुझपर भरोसा कीजिए।', idiom: 'बाएं हाथ का खेल' },
    { t: '0:11', en: 'Let’s get started right away.', hi: 'चलिए तुरंत शुरू करते हैं।' },
];

const LANES = [
    { label: 'Original', blocks: [[6, 26], [36, 56], [68, 84]], tone: 'bg-ink-4/70' },
    { label: 'Hindi', blocks: [[6, 27], [36, 57], [68, 82]], tone: 'bg-accent' },
];

function ProductFrame() {
    return (
        <div className="overflow-hidden rounded-[14px] border border-line bg-panel shadow-[var(--shadow-frame)]" aria-label="A finished Hindi dub in Nativity.Ai" role="img">
            <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
                <div className="flex min-w-0 items-center gap-2.5">
                    <span className="grid size-7 shrink-0 place-items-center rounded-md bg-sunken"><Clapperboard className="size-3.5 text-ink-2" /></span>
                    <span className="truncate text-[13px] font-medium">kitchen-vlog-ep12.mp4</span>
                    <span className="hidden rounded-full bg-ok-soft px-2 py-0.5 text-[11px] font-medium text-ok sm:inline">Ready</span>
                </div>
                <span className="inline-flex h-7 items-center gap-1.5 rounded-md bg-primary px-2.5 text-[12px] font-medium text-on-primary">
                    <Download className="size-3" /> Hindi video
                </span>
            </div>

            <div className="hidden grid-cols-[40px_1fr_1fr] gap-x-6 border-b border-line px-5 py-2.5 text-[11px] font-medium text-ink-3 sm:grid">
                <span /><span>English</span><span className="text-accent-strong">Hindi</span>
            </div>
            <ol className="divide-y divide-line px-5">
                {SCRIPT.map((line) => (
                    <li key={line.t} className="grid grid-cols-[40px_1fr] gap-x-3 py-4 sm:grid-cols-[40px_1fr_1fr] sm:gap-x-6">
                        <span className="pt-1 font-mono text-[12px] text-ink-4 tabular">{line.t}</span>
                        <p className="text-[14px] leading-relaxed text-ink-3">{line.en}</p>
                        <p className="col-start-2 text-[16px] leading-relaxed text-ink sm:col-start-3">
                            {line.idiom ? (
                                <>
                                    {line.hi.split(line.idiom)[0]}
                                    <mark className="rounded bg-accent-soft px-1 text-accent-strong">{line.idiom}</mark>
                                    {line.hi.split(line.idiom)[1]}
                                </>
                            ) : line.hi}
                        </p>
                    </li>
                ))}
            </ol>

            <div className="border-t border-line bg-sunken/60 px-5 py-5">
                <div className="relative space-y-2">
                    {LANES.map((lane) => (
                        <div key={lane.label} className="flex items-center gap-3">
                            <span className="w-14 shrink-0 text-[12px] text-ink-3">{lane.label}</span>
                            <div className="relative h-7 flex-1 rounded-md bg-field ring-1 ring-line">
                                {lane.blocks.map(([from, to]) => (
                                    <span key={from} className={`absolute inset-y-1 rounded-[3px] ${lane.tone}`} style={{ left: `${from}%`, width: `${to - from}%` }} />
                                ))}
                            </div>
                        </div>
                    ))}
                    <span className="pointer-events-none absolute -top-1.5 -bottom-1.5 w-[2px] rounded-full bg-ink" style={{ left: 'calc(4.25rem + 0.41 * (100% - 4.25rem))' }} aria-hidden />
                </div>
            </div>
        </div>
    );
}

/* ── Sections ─────────────────────────────────────────────────────────── */

function StartButton({ size = 'lg', label = 'Start dubbing' }: { size?: 'md' | 'lg'; label?: string }) {
    return (
        <>
            <SignedOut>
                <SignUpButton mode="modal" forceRedirectUrl="/new" signInForceRedirectUrl="/new">
                    <button type="button" className={buttonClass('primary', size)}>{label}<ArrowRight className="size-4" aria-hidden /></button>
                </SignUpButton>
            </SignedOut>
            <SignedIn>
                <Link href="/new" className={buttonClass('primary', size)}>{label}<ArrowRight className="size-4" aria-hidden /></Link>
            </SignedIn>
        </>
    );
}

const OUTPUTS = [
    { icon: Clapperboard, title: 'Dubbed video', body: 'Your video with the new voice, over your original music and effects.' },
    { icon: AudioLines, title: 'YouTube audio track', body: 'An .aac file to add as a second audio language in YouTube Studio.' },
    { icon: Captions, title: 'Subtitles', body: 'SRT and VTT files, timed to every line.' },
    { icon: MessageCircle, title: 'WhatsApp copy', body: 'A version under 15 MB, ready to forward.' },
    { icon: Type, title: 'YouTube title and tags', body: 'Written in the new language from the dubbed script.' },
    { icon: Scissors, title: 'Shorts', body: 'The best 45 to 90 second moments, cut and ready to dub.' },
];

const LANGS = [
    { native: 'हिन्दी', name: 'Hindi' },
    { native: 'தமிழ்', name: 'Tamil' },
    { native: 'বাংলা', name: 'Bengali' },
    { native: 'తెలుగు', name: 'Telugu' },
    { native: 'मराठी', name: 'Marathi' },
    { native: 'ગુજરાતી', name: 'Gujarati' },
    { native: 'ಕನ್ನಡ', name: 'Kannada' },
    { native: 'മലയാളം', name: 'Malayalam' },
    { native: 'اردو', name: 'Urdu' },
];

export default function Home() {
    return (
        <div className="bg-canvas">
            <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-panel focus:px-3 focus:py-2">Skip to content</a>

            <header className="sticky top-0 z-30 border-b border-line/70 bg-canvas/85 backdrop-blur">
                <div className="mx-auto flex h-16 max-w-[1200px] items-center justify-between px-5 sm:px-8">
                    <Link href="/" aria-label="Nativity.Ai home"><Logo /></Link>
                    <nav className="hidden items-center gap-7 text-sm text-ink-2 md:flex" aria-label="Sections">
                        <a href="#how" className="transition-colors hover:text-ink">How it works</a>
                        <a href="#outputs" className="transition-colors hover:text-ink">What you get</a>
                        <a href="#languages" className="transition-colors hover:text-ink">Languages</a>
                    </nav>
                    <div className="flex items-center gap-2">
                        <SignedOut>
                            <SignInButton mode="modal" forceRedirectUrl="/projects">
                                <button type="button" className={buttonClass('ghost', 'md')}>Sign in</button>
                            </SignInButton>
                        </SignedOut>
                        <SignedIn>
                            <Link href="/projects" className={buttonClass('ghost', 'md')}>Your projects</Link>
                        </SignedIn>
                        <span className="hidden sm:inline-flex"><StartButton size="md" /></span>
                    </div>
                </div>
            </header>

            <main id="main">
                {/* Hero */}
                <section className="mx-auto grid max-w-[1240px] items-center gap-12 px-5 pb-20 pt-14 sm:px-8 lg:min-h-[calc(100dvh-64px)] lg:grid-cols-[minmax(0,9fr)_minmax(0,11fr)] lg:gap-16 lg:py-16">
                    <div>
                        <h1 className="text-[40px] font-semibold leading-[1.05] tracking-[-0.035em] sm:text-[52px] lg:text-[58px]">
                            AI dubbing for Indian creators
                        </h1>
                        <p className="mt-5 max-w-[34rem] text-[17px] leading-relaxed text-ink-2">
                            Upload a video in English or any Indian language and get it back in Hindi, Tamil, Bengali, Telugu, Marathi, Gujarati, Kannada, Malayalam or Urdu, one language or several at once. Idioms are adapted, and every line is timed to the speaker over your original music.
                        </p>
                        <div className="mt-8 flex flex-wrap gap-3">
                            <StartButton />
                            <a href="#how" className={buttonClass('secondary', 'lg')}>See how it works</a>
                        </div>
                        <ul className="mt-8 flex flex-wrap gap-x-5 gap-y-2 text-[13px] text-ink-3">
                            {['5 Indian languages', 'YouTube audio tracks', 'Shorts from every video'].map((f) => (
                                <li key={f} className="inline-flex items-center gap-1.5"><Check className="size-3.5 text-accent-strong" aria-hidden />{f}</li>
                            ))}
                        </ul>
                    </div>
                    <ProductFrame />
                </section>

                {/* How it works */}
                <section id="how" className="scroll-mt-16 border-t border-line bg-panel">
                    <div className="mx-auto max-w-[1200px] px-5 py-24 sm:px-8">
                        <h2 className="max-w-xl text-[32px] font-semibold leading-tight tracking-[-0.03em] sm:text-[40px]">One upload, a dub in minutes</h2>
                        <p className="mt-4 max-w-xl text-[17px] leading-relaxed text-ink-3">No editing software and no voice artists. Most videos are ready in 1 to 5 minutes.</p>
                        <ol className="mt-14 grid gap-10 md:grid-cols-3 md:gap-8">
                            {[
                                { n: '1', title: 'Upload your video', body: 'MP4, MOV or WebM up to 500 MB, straight from your editor’s export.' },
                                { n: '2', title: 'Choose a language', body: 'Gemini transcribes the speech and rewrites each line for that audience.' },
                                { n: '3', title: 'Download and publish', body: 'Compare with the original, then take the video, audio track and subtitles.' },
                            ].map((step) => (
                                <li key={step.n} className="border-t border-ink pt-5">
                                    <span className="font-mono text-sm text-accent-strong tabular">{step.n}</span>
                                    <h3 className="mt-3 text-lg font-semibold tracking-[-0.015em]">{step.title}</h3>
                                    <p className="mt-2 text-[15px] leading-relaxed text-ink-3">{step.body}</p>
                                </li>
                            ))}
                        </ol>
                    </div>
                </section>

                {/* Meaning and timing */}
                <section className="border-t border-line">
                    <div className="mx-auto grid max-w-[1200px] gap-14 px-5 py-24 sm:px-8 lg:grid-cols-2 lg:items-center">
                        <div>
                            <h2 className="text-[32px] font-semibold leading-tight tracking-[-0.03em] sm:text-[40px]">Translated for meaning, timed to the speaker</h2>
                            <p className="mt-4 max-w-lg text-[17px] leading-relaxed text-ink-3">
                                Idioms become the ones your audience uses. Each line is fitted into the time the original speaker took, sped up 2x at most, and the original music stays under it.
                            </p>
                        </div>
                        <div className="space-y-3">
                            <div className="rounded-[var(--radius-panel)] border border-line bg-panel p-6">
                                <div className="text-xs font-medium text-ink-3">English</div>
                                <p className="mt-2 text-xl tracking-[-0.01em]">Today’s recipe is a <span className="text-ink-3 line-through decoration-ink-4">piece of cake</span>.</p>
                            </div>
                            <div className="rounded-[var(--radius-panel)] border border-accent-line bg-accent-soft p-6">
                                <div className="text-xs font-medium text-accent-strong">Hindi</div>
                                <p className="mt-2 text-2xl leading-snug">आज की रेसिपी <span className="font-semibold text-accent-strong">बाएं हाथ का खेल</span> है।</p>
                                <p className="mt-3 text-[13px] text-ink-2">Not “केक का टुकड़ा”. The idiom Hindi speakers use for “very easy”.</p>
                            </div>
                        </div>
                    </div>
                </section>

                {/* Outputs */}
                <section id="outputs" className="scroll-mt-16 border-t border-line bg-panel">
                    <div className="mx-auto max-w-[1200px] px-5 py-24 sm:px-8">
                        <h2 className="max-w-xl text-[32px] font-semibold leading-tight tracking-[-0.03em] sm:text-[40px]">Every file you need to publish</h2>
                        <p className="mt-4 max-w-xl text-[17px] leading-relaxed text-ink-3">Each dub comes with the formats Indian creators post every day.</p>
                        <ul className="mt-14 grid gap-x-10 gap-y-9 sm:grid-cols-2 lg:grid-cols-3">
                            {OUTPUTS.map(({ icon: Icon, title, body }) => (
                                <li key={title} className="flex gap-4">
                                    <Icon className="mt-0.5 size-5 shrink-0 text-ink" strokeWidth={1.75} aria-hidden />
                                    <div>
                                        <h3 className="text-[15px] font-semibold">{title}</h3>
                                        <p className="mt-1 text-[15px] leading-relaxed text-ink-3">{body}</p>
                                    </div>
                                </li>
                            ))}
                        </ul>
                    </div>
                </section>

                {/* Languages */}
                <section id="languages" className="scroll-mt-16 border-t border-line">
                    <div className="mx-auto max-w-[1200px] px-5 py-24 sm:px-8">
                        <h2 className="text-[32px] font-semibold leading-tight tracking-[-0.03em] sm:text-[40px]">Nine Indian languages</h2>
                        <ul className="mt-12 grid grid-cols-2 gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-3">
                            {LANGS.map((l) => (
                                <li key={l.name} className="bg-panel px-6 py-8">
                                    <div className="text-[34px] leading-none">{l.native}</div>
                                    <div className="mt-4 text-sm text-ink-3">{l.name}</div>
                                </li>
                            ))}
                        </ul>
                    </div>
                </section>

                {/* Close */}
                <section className="border-t border-line bg-deep">
                    <div className="mx-auto flex max-w-[1200px] flex-col items-start gap-8 px-5 py-24 sm:px-8 lg:flex-row lg:items-end lg:justify-between">
                        <div>
                            <h2 className="text-[32px] font-semibold leading-tight tracking-[-0.03em] sm:text-[44px]">Dub your next video into Hindi</h2>
                            <p className="mt-3 text-[17px] text-ink-3">Or any of eight more Indian languages. Most videos are ready in 1 to 5 minutes.</p>
                        </div>
                        <div>
                            <StartButton />
                        </div>
                    </div>
                </section>
            </main>

            <footer className="border-t border-line">
                <div className="mx-auto flex max-w-[1200px] flex-col gap-4 px-5 py-8 text-sm text-ink-3 sm:flex-row sm:items-center sm:justify-between sm:px-8">
                    <Logo />
                    <span>© 2026 Nativity.Ai</span>
                </div>
            </footer>
        </div>
    );
}
