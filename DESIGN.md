# Nativity.ai design system

Premium, familiar creator tool at the craft level of Descript and ElevenLabs (the owner's chosen bar). The video and its script lead; the chrome stays quiet.

## Colour
Restrained: neutrals plus one accent. Tokens live in `frontend/src/app/globals.css` (`@theme`).

| Token | Value | Use |
|---|---|---|
| canvas | #fbfbfc | page ground |
| panel | #ffffff | panels, cards, sidebar |
| sunken | #f4f4f6 | hover rows, icon tiles, segmented controls |
| line / line-strong | #e7e7eb / #d4d4da | hairline borders |
| ink / ink-2 / ink-3 / ink-4 | #111114 / #3f3f48 / #6b6b76 / #9a9aa4 | text; ink-4 only for decoration and timecodes |
| accent | #ea580c | progress bars, selection borders, the dubbed line, focus ring |
| accent-strong | #c2410c | accent text on white (AA) |
| accent-soft / accent-line | #fff1e8 / #fcd3b6 | selected tiles, highlighted idiom |
| ok / bad (+ soft) | #15803d / #b42318 | Ready and Failed status, errors, destructive buttons |

Primary buttons are solid ink, not accent. The accent is never decoration.

## Type
Geist for everything; Geist Mono only for timecodes and durations. Indic scripts fall back to Noto Sans Devanagari, Tamil, Bengali and Telugu (loaded only when used). App scale is fixed rem: page title 26px semibold, section 15–17px semibold, body 14–15px, meta 13px. The landing page goes up to 58px for the h1, with tracking at -0.035em.

## Shape and depth
Controls 8px radius, panels 12px, dialogs 14px. Elevation is a hairline border. Shadows only on overlays (dialog, toasts) and the landing hero's product frame.

## Components (frontend/src/components)
- `ui.tsx`: Button (primary, secondary, ghost, danger; sm, md, lg), LinkButton, StatusBadge (Queued, Processing, Ready, Failed), Panel, PageHeader, Skeleton, Spinner, Logo.
- `confirm-dialog.tsx`: native `<dialog>` for destructive confirmations only.
- `dropzone.tsx`: video picker with preview, size, duration and upload progress.
- `app-shell.tsx`: 248px sidebar on desktop (New dub, Projects, Shorts, account), top bar plus full-screen menu on mobile.
- `project-parts.tsx`: JobProgress, ComparePlayer (Dubbed / Original switch keeping time), DownloadRow, Script, CulturalNotes, YouTubeDetails.

## Motion
150 ms colour transitions, 0.98 press scale on buttons, progress bars ease out. No entrance animations in the app; reduced motion disables all of it.

## Layout
App content max 1120px; forms max 880px. Project page: player and tabs on the left, downloads and Shorts in a sticky 320px column; on phones downloads follow the player.

## Rules
No emojis, no eyebrow labels, no gradient text, no glass, no side stripes on cards, no invented proof (reviews, customer counts, prices).
