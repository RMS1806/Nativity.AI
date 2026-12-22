# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Indian video creators (YouTube channels, Instagram/Reels creators, small media teams) who record in one language and want the same video in other Indian languages. They upload a finished video, pick a language, and download a dubbed version, a dub-only audio track for YouTube's multi-language audio, subtitles and short clips. They come back repeatedly; this is a working tool, not a one-off visit. (Confirmed by the user: "the actual site that the creators will use".)

Secondary: the Bharat AI Launchpad 2027 jury, who try the same product during prototype testing (9 to 12 Jan 2027). They see the real product, not a demo build.

## Product Purpose
Dub a video into another Indian language with the meaning adapted, not translated word for word, timed to the original speaker, at a small fraction of studio cost. Success: a creator gets a usable dub of a 10-minute video in minutes, without editing software.

## Positioning
Transcreation for Indian languages: idioms and cultural references are adapted ("piece of cake" becomes बाएं हाथ का खेल), and every line is fitted to the original speaker's timing over the original music and effects. Outputs are built for how Indian creators publish: YouTube audio tracks, WhatsApp-sized copies, Shorts.

## Operating Context
Creators work from a laptop browser, often after editing in Premiere/CapCut/DaVinci, and publish to YouTube Studio, Instagram and WhatsApp. Jobs take minutes, so the user waits, leaves, and returns to a library of past work. Many users are on mid-range laptops and phones and on Indian mobile networks.

## Capabilities and Constraints
- Full video dub: upload, pick target language, processing with live progress, result with dubbed video, YouTube audio track (.aac), WhatsApp copy (when over 15 MB), subtitles (VTT, and SRT export), cultural adaptation notes with a quality score, YouTube title/description/tags generation.
- Audio-only dub: upload a video, get a dubbed .aac track.
- Shorts: cut 45 to 90 s clips from a finished dub or from a raw upload; play, download, delete; dub a short into another language.
- Library: all past jobs with status, delete (removes files).
- Languages today: Hindi, Tamil, Bengali, Telugu, Marathi (target). Source language is assumed English today; Gujarati, Kannada, Malayalam, Urdu and English targets and any-source are planned (hackathon backlog).
- Sign-in with Clerk; every app page requires sign-in. Backend: FastAPI on Render, jobs run one at a time, typical job takes 1 to 5 minutes; Gemini may be slow or overloaded (the app retries and falls back across models).
- Frontend: Next.js 16 + React 19 + Tailwind 4, deployed on Vercel.

## Brand Commitments
Name: Nativity.ai. The user wants it to feel like a premium, trustworthy product creators rely on, not a playful or experimental one. Logo, colours, fonts and the current neo-brutalist look are not commitments (the user dislikes the current UI). No emojis.

## Evidence on Hand
No testimonials, customer logos, usage numbers or pricing exist; do not invent any. Real product facts only: the five languages, the outputs listed above, the 2.0x speed cap, WhatsApp 15 MB limit, YouTube audio-track workflow.

## Product Principles
1. The creator's video is the hero; the interface stays out of the way.
2. Always show where a job is and what happens next; waiting must feel safe.
3. One obvious next action per screen.
4. Plain language a creator uses, never pipeline jargon.
5. Nothing claimed that the product doesn't do today.

## Accessibility & Inclusion
WCAG AA contrast, full keyboard use, visible focus, reduced-motion respected. Indic scripts (Devanagari, Tamil, Bengali, Telugu) must render well wherever language names or translated text appear.
