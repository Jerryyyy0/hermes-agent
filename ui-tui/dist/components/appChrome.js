import { jsxs as _jsxs, jsx as _jsx, Fragment as _Fragment } from "react/jsx-runtime";
import { Box, Text } from '@hermes/ink';
import { useStore } from '@nanostores/react';
import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import { $delegationState } from '../app/delegationStore.js';
import { $turnState } from '../app/turnStore.js';
import { FACES } from '../content/faces.js';
import { VERBS } from '../content/verbs.js';
import { fmtDuration } from '../domain/messages.js';
import { stickyPromptFromViewport } from '../domain/viewport.js';
import { buildSubagentTree, treeTotals, widthByDepth } from '../lib/subagentTree.js';
import { fmtK } from '../lib/text.js';
const FACE_TICK_MS = 2500;
const HEART_COLORS = ['#ff5fa2', '#ff4d6d'];
function FaceTicker({ color, startedAt }) {
    const [tick, setTick] = useState(() => Math.floor(Math.random() * 1000));
    const [now, setNow] = useState(() => Date.now());
    useEffect(() => {
        const face = setInterval(() => setTick(n => n + 1), FACE_TICK_MS);
        const clock = setInterval(() => setNow(Date.now()), 1000);
        return () => {
            clearInterval(face);
            clearInterval(clock);
        };
    }, []);
    return (_jsxs(Text, { color: color, children: [FACES[tick % FACES.length], " ", VERBS[tick % VERBS.length], "\u2026", startedAt ? ` · ${fmtDuration(now - startedAt)}` : ''] }));
}
function ctxBarColor(pct, t) {
    if (pct == null) {
        return t.color.dim;
    }
    if (pct >= 95) {
        return t.color.statusCritical;
    }
    if (pct > 80) {
        return t.color.statusBad;
    }
    if (pct >= 50) {
        return t.color.statusWarn;
    }
    return t.color.statusGood;
}
function ctxBar(pct, w = 10) {
    const p = Math.max(0, Math.min(100, pct ?? 0));
    const filled = Math.round((p / 100) * w);
    return '█'.repeat(filled) + '░'.repeat(w - filled);
}
function SpawnHud({ t }) {
    // Tight HUD that only appears when the session is actually fanning out.
    // Colour escalates to warn/error as depth or concurrency approaches the cap.
    const delegation = useStore($delegationState);
    const turn = useStore($turnState);
    const tree = useMemo(() => buildSubagentTree(turn.subagents), [turn.subagents]);
    const totals = useMemo(() => treeTotals(tree), [tree]);
    if (!totals.descendantCount && !delegation.paused) {
        return null;
    }
    const maxDepth = delegation.maxSpawnDepth;
    const maxConc = delegation.maxConcurrentChildren;
    const depth = Math.max(0, totals.maxDepthFromHere);
    const active = totals.activeCount;
    // `max_concurrent_children` is a per-parent cap, not a global one.
    // `activeCount` sums every running agent across the tree and would
    // over-warn for multi-orchestrator runs.  The widest level of the tree
    // is a closer proxy to "most concurrent spawns that could be hitting a
    // single parent's slot budget".
    const widestLevel = widthByDepth(tree).reduce((a, b) => Math.max(a, b), 0);
    const depthRatio = maxDepth ? depth / maxDepth : 0;
    const concRatio = maxConc ? widestLevel / maxConc : 0;
    const ratio = Math.max(depthRatio, concRatio);
    const color = delegation.paused || ratio >= 1 ? t.color.error : ratio >= 0.66 ? t.color.warn : t.color.dim;
    const pieces = [];
    if (delegation.paused) {
        pieces.push('⏸ paused');
    }
    if (totals.descendantCount > 0) {
        const depthLabel = maxDepth ? `${depth}/${maxDepth}` : `${depth}`;
        pieces.push(`d${depthLabel}`);
        if (active > 0) {
            // Label pairs the widest-level count (drives concRatio above) with
            // the total active count for context.  `W/cap` triggers the warn,
            // `+N` is everything else currently running across the tree.
            const extra = Math.max(0, active - widestLevel);
            const widthLabel = maxConc ? `${widestLevel}/${maxConc}` : `${widestLevel}`;
            const suffix = extra > 0 ? `+${extra}` : '';
            pieces.push(`⚡${widthLabel}${suffix}`);
        }
    }
    const atCap = depthRatio >= 1 || concRatio >= 1;
    return (_jsxs(Text, { color: color, children: [atCap ? ' │ ⚠ ' : ' │ ', pieces.join(' ')] }));
}
function SessionDuration({ startedAt }) {
    const [now, setNow] = useState(() => Date.now());
    useEffect(() => {
        setNow(Date.now());
        const id = setInterval(() => setNow(Date.now()), 1000);
        return () => clearInterval(id);
    }, [startedAt]);
    return fmtDuration(now - startedAt);
}
export function GoodVibesHeart({ tick, t }) {
    const [active, setActive] = useState(false);
    const [color, setColor] = useState(t.color.amber);
    useEffect(() => {
        if (tick <= 0) {
            return;
        }
        const palette = [...HEART_COLORS, t.color.amber];
        setColor(palette[Math.floor(Math.random() * palette.length)]);
        setActive(true);
        const id = setTimeout(() => setActive(false), 650);
        return () => clearTimeout(id);
    }, [t.color.amber, tick]);
    if (!active) {
        return null;
    }
    return _jsx(Text, { color: color, children: "\u2665" });
}
export function StatusRule({ cwdLabel, cols, busy, status, statusColor, model, usage, bgCount, sessionStartedAt, showCost, turnStartedAt, voiceLabel, t }) {
    const pct = usage.context_percent;
    const barColor = ctxBarColor(pct, t);
    const ctxLabel = usage.context_max
        ? `${fmtK(usage.context_used ?? 0)}/${fmtK(usage.context_max)}`
        : usage.total > 0
            ? `${fmtK(usage.total)} tok`
            : '';
    const bar = usage.context_max ? ctxBar(pct) : '';
    const leftWidth = Math.max(12, cols - cwdLabel.length - 3);
    return (_jsxs(Box, { height: 1, children: [_jsx(Box, { flexShrink: 1, width: leftWidth, children: _jsxs(Text, { color: t.color.bronze, wrap: "truncate-end", children: ['─ ', busy ? (_jsx(FaceTicker, { color: statusColor, startedAt: turnStartedAt })) : (_jsx(Text, { color: statusColor, children: status })), _jsxs(Text, { color: t.color.dim, children: [" \u2502 ", model] }), ctxLabel ? _jsxs(Text, { color: t.color.dim, children: [" \u2502 ", ctxLabel] }) : null, bar ? (_jsxs(Text, { color: t.color.dim, children: [' │ ', _jsxs(Text, { color: barColor, children: ["[", bar, "]"] }), " ", _jsx(Text, { color: barColor, children: pct != null ? `${pct}%` : '' })] })) : null, sessionStartedAt ? (_jsxs(Text, { color: t.color.dim, children: [' │ ', _jsx(SessionDuration, { startedAt: sessionStartedAt })] })) : null, _jsx(SpawnHud, { t: t }), voiceLabel ? (_jsxs(Text, { color: voiceLabel.startsWith('●')
                                ? t.color.error
                                : voiceLabel.startsWith('◉')
                                    ? t.color.warn
                                    : t.color.dim, children: [' │ ', voiceLabel] })) : null, bgCount > 0 ? _jsxs(Text, { color: t.color.dim, children: [" \u2502 ", bgCount, " bg"] }) : null, showCost && typeof usage.cost_usd === 'number' ? (_jsxs(Text, { color: t.color.dim, children: [" \u2502 $", usage.cost_usd.toFixed(4)] })) : null] }) }), _jsx(Text, { color: t.color.bronze, children: " \u2500 " }), _jsx(Text, { color: t.color.label, children: cwdLabel })] }));
}
export function FloatBox({ children, color }) {
    return (_jsx(Box, { alignSelf: "flex-start", borderColor: color, borderStyle: "double", flexDirection: "column", marginTop: 1, opaque: true, paddingX: 1, children: children }));
}
export function StickyPromptTracker({ messages, offsets, scrollRef, onChange }) {
    useSyncExternalStore(useCallback((cb) => scrollRef.current?.subscribe(cb) ?? (() => { }), [scrollRef]), () => {
        const { atBottom, top } = getStickyViewport(scrollRef.current);
        return atBottom ? -1 - top : top;
    }, () => NaN);
    const { atBottom, bottom, top } = getStickyViewport(scrollRef.current);
    const text = stickyPromptFromViewport(messages, offsets, top, bottom, atBottom);
    useEffect(() => onChange(text), [onChange, text]);
    return null;
}
export function TranscriptScrollbar({ scrollRef, t }) {
    useSyncExternalStore(useCallback((cb) => scrollRef.current?.subscribe(cb) ?? (() => { }), [scrollRef]), () => {
        const s = scrollRef.current;
        if (!s) {
            return NaN;
        }
        const vp = Math.max(0, s.getViewportHeight());
        const total = Math.max(vp, s.getScrollHeight());
        const top = Math.max(0, s.getScrollTop() + s.getPendingDelta());
        const thumb = total > vp ? Math.max(1, Math.round((vp * vp) / total)) : vp;
        const travel = Math.max(1, vp - thumb);
        const thumbTop = total > vp ? Math.round((top / Math.max(1, total - vp)) * travel) : 0;
        return `${thumbTop}:${thumb}:${vp}`;
    }, () => '');
    const [hover, setHover] = useState(false);
    const [grab, setGrab] = useState(null);
    const s = scrollRef.current;
    const vp = Math.max(0, s?.getViewportHeight() ?? 0);
    if (!vp) {
        return _jsx(Box, { width: 1 });
    }
    const total = Math.max(vp, s?.getScrollHeight() ?? vp);
    const scrollable = total > vp;
    const thumb = scrollable ? Math.max(1, Math.round((vp * vp) / total)) : vp;
    const travel = Math.max(1, vp - thumb);
    const pos = Math.max(0, (s?.getScrollTop() ?? 0) + (s?.getPendingDelta() ?? 0));
    const thumbTop = scrollable ? Math.round((pos / Math.max(1, total - vp)) * travel) : 0;
    const thumbColor = grab !== null ? t.color.gold : hover ? t.color.amber : t.color.bronze;
    const trackColor = hover ? t.color.bronze : t.color.dim;
    const jump = (row, offset) => {
        if (!s || !scrollable) {
            return;
        }
        s.scrollTo(Math.round((Math.max(0, Math.min(travel, row - offset)) / travel) * Math.max(0, total - vp)));
    };
    return (_jsx(Box, { flexDirection: "column", onMouseDown: (e) => {
            const row = Math.max(0, Math.min(vp - 1, e.localRow ?? 0));
            const off = row >= thumbTop && row < thumbTop + thumb ? row - thumbTop : Math.floor(thumb / 2);
            setGrab(off);
            jump(row, off);
        }, onMouseDrag: (e) => jump(Math.max(0, Math.min(vp - 1, e.localRow ?? 0)), grab ?? Math.floor(thumb / 2)), onMouseEnter: () => setHover(true), onMouseLeave: () => setHover(false), onMouseUp: () => setGrab(null), width: 1, children: !scrollable ? (_jsxs(Text, { color: trackColor, dim: true, children: [' \n'.repeat(Math.max(0, vp - 1)), ' '] })) : (_jsxs(_Fragment, { children: [thumbTop > 0 ? (_jsx(Text, { color: trackColor, dim: !hover, children: `${'│\n'.repeat(Math.max(0, thumbTop - 1))}${thumbTop > 0 ? '│' : ''}` })) : null, thumb > 0 ? (_jsx(Text, { color: thumbColor, children: `${'┃\n'.repeat(Math.max(0, thumb - 1))}${thumb > 0 ? '┃' : ''}` })) : null, vp - thumbTop - thumb > 0 ? (_jsx(Text, { color: trackColor, dim: !hover, children: `${'│\n'.repeat(Math.max(0, vp - thumbTop - thumb - 1))}${vp - thumbTop - thumb > 0 ? '│' : ''}` })) : null] })) }));
}
function getStickyViewport(s) {
    const top = Math.max(0, (s?.getScrollTop() ?? 0) + (s?.getPendingDelta() ?? 0));
    const vp = Math.max(0, s?.getViewportHeight() ?? 0);
    const total = Math.max(vp, s?.getScrollHeight() ?? vp);
    return {
        atBottom: (s?.isSticky() ?? true) || top + vp >= total - 2,
        bottom: top + vp,
        top
    };
}
