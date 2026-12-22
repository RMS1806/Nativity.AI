'use client';

import { useEffect, useRef } from 'react';
import { cn } from '@/lib/format';

/*
  Nativity.Ai logo: the N whose three strokes fold into a play button.

  At rest the mark is an N with a soft voice wave in its diagonal. On hover
  (or keyboard focus of the link around it) the three strokes travel and
  re-form as a play triangle, which then "speaks": a gentle pulse plus echo
  rings rolling out of its tip. Leaving at any moment eases back to the N.
  Reduced motion keeps the still N.
*/

const CREAM = '#f6ece8';
const BLUSH = '#f0b9a6';

type Pt = [number, number];
type Seg = { a: Pt; c: Pt; b: Pt };

const mid = (p: Pt, q: Pt): Pt => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
const line = (a: Pt, b: Pt): Seg => ({ a, c: mid(a, b), b });
const lerp = (p: Pt, q: Pt, u: number): Pt => [p[0] + (q[0] - p[0]) * u, p[1] + (q[1] - p[1]) * u];
const clamp = (x: number) => Math.min(Math.max(x, 0), 1);
const easeInOut = (x: number) => { x = clamp(x); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const speech = (t: number) => 0.6 + 0.4 * Math.sin(t * 7.3) * Math.sin(t * 3.1 + 1);

// The N (left upright, diagonal, right upright) and the play triangle it becomes.
const N: Seg[] = [line([12, 38], [12, 10]), line([12, 10], [36, 38]), line([36, 38], [36, 10])];
const PLAY: Seg[] = [line([14, 38], [14, 10]), line([14, 10], [37, 24]), line([37, 24], [14, 38])];
const PLAY_CENTER: Pt = [21, 24];

/** Points of a quadratic stroke, offset along its normal by a centred sine wave. */
function strokePath(s: Seg, amp: number, cycles: number, phase: number): string {
    let d = '';
    const n = 30;
    for (let i = 0; i <= n; i++) {
        const u = i / n, w = 1 - u;
        const x = w * w * s.a[0] + 2 * w * u * s.c[0] + u * u * s.b[0];
        const y = w * w * s.a[1] + 2 * w * u * s.c[1] + u * u * s.b[1];
        const dx = 2 * w * (s.c[0] - s.a[0]) + 2 * u * (s.b[0] - s.c[0]);
        const dy = 2 * w * (s.c[1] - s.a[1]) + 2 * u * (s.b[1] - s.c[1]);
        const len = Math.hypot(dx, dy) || 1;
        const off = amp * Math.sin(Math.PI * u) * Math.sin(2 * Math.PI * cycles * u - phase);
        d += `${i ? ' L' : 'M'}${(x - (dy / len) * off).toFixed(2)} ${(y + (dx / len) * off).toFixed(2)}`;
    }
    return d;
}

/** SVG markup for the mark at hover level `lv` (0 = N, 1 = play) and time `t`. */
export function markMarkup(lv: number, t: number, sw: number): string {
    const live = clamp((lv - 0.62) / 0.38); // speaking only once the play shape has formed
    const pulse = 1 + live * 0.05 * speech(t) * Math.sin(t * 7);
    let out = '';
    for (let i = 0; i < 3; i++) {
        const u = easeInOut((lv - i * 0.1) / 0.8);
        let s: Seg = { a: lerp(N[i].a, PLAY[i].a, u), c: lerp(N[i].c, PLAY[i].c, u), b: lerp(N[i].b, PLAY[i].b, u) };
        const [cx, cy] = PLAY_CENTER;
        const scale = (p: Pt): Pt => [cx + (p[0] - cx) * pulse, cy + (p[1] - cy) * pulse];
        s = { a: scale(s.a), c: scale(s.c), b: scale(s.b) };
        const amp = i === 1 ? 1.5 * (1 - u) : 0; // the voice wave in the diagonal fades as it folds
        out += `<path d="${strokePath(s, amp, 2, t * 1.5)}" fill="none" stroke="${i === 1 ? BLUSH : CREAM}" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round"/>`;
    }
    // Echo rings rolling out of the play button's tip.
    for (let j = 0; j < 3; j++) {
        const p = (t * 0.85 + j / 3) % 1;
        const r = 3 + p * 10;
        const op = (1 - p) * live * 0.9;
        if (op < 0.01) continue;
        const x = 37, y = 24, spread = 0.75;
        const x0 = x + r * Math.cos(-spread), y0 = y + r * Math.sin(-spread);
        const x1 = x + r * Math.cos(spread), y1 = y + r * Math.sin(spread);
        out += `<path d="M${x0.toFixed(2)} ${y0.toFixed(2)} A${r.toFixed(2)} ${r.toFixed(2)} 0 0 1 ${x1.toFixed(2)} ${y1.toFixed(2)}" fill="none" stroke="${BLUSH}" stroke-width="${(sw * 0.45).toFixed(2)}" stroke-linecap="round" opacity="${op.toFixed(2)}"/>`;
    }
    return out;
}

export function Logo({ size = 26, showName = true, className }: { size?: number; showName?: boolean; className?: string }) {
    const rootRef = useRef<HTMLSpanElement>(null);
    const svgRef = useRef<SVGSVGElement>(null);
    const strokeWidth = size <= 30 ? 6 : 5;

    useEffect(() => {
        const root = rootRef.current, svg = svgRef.current;
        if (!root || !svg) return;
        const paint = (lv: number, t: number) => { svg.innerHTML = markMarkup(lv, t, strokeWidth); };
        paint(0, 0);
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

        // Hover or focus anywhere on the surrounding link plays the motion.
        const host: HTMLElement = root.closest('a, button') ?? root;
        let target = 0, level = 0, t = 0, last = 0, frame = 0;
        const tick = (now: number) => {
            const dt = Math.min((now - last) / 1000, 0.05);
            last = now;
            t += dt;
            level += (target - level) * (1 - Math.exp(-dt * (target ? 2.6 : 3)));
            if (!target && level < 0.002) { level = 0; paint(0, t); frame = 0; return; }
            paint(level, t);
            frame = requestAnimationFrame(tick);
        };
        const run = (on: boolean) => {
            target = on ? 1 : 0;
            if (!frame) { last = performance.now(); frame = requestAnimationFrame(tick); }
        };
        const enter = () => run(true), leave = () => run(false);
        const focus = () => { if (host.matches(':focus-visible')) run(true); };
        host.addEventListener('pointerenter', enter);
        host.addEventListener('pointerleave', leave);
        host.addEventListener('focus', focus);
        host.addEventListener('blur', leave);
        return () => {
            host.removeEventListener('pointerenter', enter);
            host.removeEventListener('pointerleave', leave);
            host.removeEventListener('focus', focus);
            host.removeEventListener('blur', leave);
            if (frame) cancelAnimationFrame(frame);
        };
    }, [strokeWidth]);

    return (
        <span ref={rootRef} className={cn('inline-flex items-center gap-2.5 font-semibold tracking-[-0.025em] text-ink', className)}>
            <svg ref={svgRef} viewBox="0 0 48 48" width={size} height={size} aria-hidden className="shrink-0 overflow-visible" />
            {showName && (
                <span className="text-[17px] leading-none">Nativity<span className="text-accent">.Ai</span></span>
            )}
        </span>
    );
}
