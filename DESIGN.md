# Nativity.ai design system

Premium, familiar creator tool at the craft level of Descript and ElevenLabs (the owner's chosen bar). The video and its script lead; the chrome stays quiet.

## Colour
Oxblood and blush (chosen by the owner): wine-red grounds, warm light text, one blush accent. Dark scheme (`color-scheme: dark`). Tokens live in `frontend/src/app/globals.css` (`@theme`); no component hardcodes a colour.

| Token | Value | Use |
|---|---|---|
| canvas | #2a1418 | page ground |
| panel | #341a1f | panels, cards, sidebar |
| sunken / hover / field | #3d2127 / #3a1d23 / #2f171b | icon tiles and tracks / row hover / text and code fields |
| deep / screen | #1e0d10 / #140a0c | landing close band / behind video |
| line / line-strong | #4a2830 / #5e353d | hairline borders |
| ink / ink-2 / ink-3 / ink-4 | #f6ece8 / #e6d2cc / #c7a9a8 / #ab8b8c | text (all at least 4.5:1 on panel) |
| primary / primary-hover / on-primary | #f0b9a6 / #f6cbbb / #2a1418 | primary buttons, logo |
| accent / accent-strong / accent-soft / accent-line | #f0b9a6 / #f6d3c6 / #4a2a2c / #7a4a45 | progress, selection, the dubbed line, focus |
| ok, bad (+ soft) | #8fd9ae, #ff9f94 | Ready and Failed status, errors |
| danger / on-danger | #e8695e / #2a1418 | destructive buttons |

Clerk's sign-in and the toasts are themed with the same values in `layout.tsx`.

## Type
Geist for everything; Geist Mono only for timecodes and durations. Indic scripts fall back to Noto Sans Devanagari, Tamil, Bengali and Telugu (loaded only when used). App scale is fixed rem: page title 26px semibold, section 15–17px semibold, body 14–15px, meta 13px. The landing page goes up to 58px for the h1, with tracking at -0.035em.

## Shape and depth
Controls 8px radius, panels 12px, dialogs 14px. Elevation is a hairline border. Shadows only on overlays (dialog, toasts) and the landing hero's product frame.

## Components (frontend/src/components)
- `ui.tsx`: Button (primary, secondary, ghost, danger; sm, md, lg), LinkButton, StatusBadge (Queued, Processing, Ready, Failed), Panel, PageHeader, Skeleton, Spinner.
- `logo.tsx`: the Nativity.Ai mark. At rest an N (cream uprights, blush diagonal with a soft voice wave); on hover or keyboard focus of its link the three strokes fold into a play button that pulses and sends out echo rings, easing back when the pointer leaves. Reduced motion shows the still N. The favicon (`app/icon.svg`) is the still N.
- `confirm-dialog.tsx`: native `<dialog>` for destructive confirmations only.
- `dropzone.tsx`: video picker with preview, size, duration and upload progress.
- `app-shell.tsx`: 248px sidebar on desktop (New dub, Projects, Shorts, account), top bar plus full-screen menu on mobile.
- `rename.tsx`: inline rename for projects, Shorts and Shorts source videos (Enter saves, Escape cancels; for projects an empty name resets to the file name).
- `project-parts.tsx`: JobProgress, ComparePlayer (Dubbed / Original switch keeping time), DownloadRow, Script, CulturalNotes, YouTubeDetails.

## Motion
150 ms colour transitions, 0.98 press scale on buttons, progress bars ease out. No entrance animations in the app; reduced motion disables all of it.

## Layout
App content max 1120px; forms max 880px. Project page: player and tabs on the left, downloads and Shorts in a sticky 320px column; on phones downloads follow the player.

## Rules
No emojis, no eyebrow labels, no gradient text, no glass, no side stripes on cards, no invented proof (reviews, customer counts, prices).
