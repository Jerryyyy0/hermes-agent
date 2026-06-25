import { createElement as _createElement } from "react";
import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
import { Box, NoSelect, Text } from '@hermes/ink';
import { memo, useEffect, useMemo, useState } from 'react';
import spinners from 'unicode-animations';
import { THINKING_COT_MAX } from '../config/limits.js';
import { sectionMode } from '../domain/details.js';
import { buildSubagentTree, fmtCost, fmtTokens, formatSummary as formatSpawnSummary, hotnessBucket, peakHotness, sparkline, treeTotals, widthByDepth } from '../lib/subagentTree.js';
import { compactPreview, estimateTokensRough, fmtK, formatToolCall, parseToolTrailResultLine, pick, thinkingPreview, toolTrailLabel } from '../lib/text.js';
const THINK = ['helix', 'breathe', 'orbit', 'dna', 'waverows', 'snake', 'pulse'];
const TOOL = ['cascade', 'scan', 'diagswipe', 'fillsweep', 'rain', 'columns', 'sparkle'];
const fmtElapsed = (ms) => {
    const sec = Math.max(0, ms) / 1000;
    return sec < 10 ? `${sec.toFixed(1)}s` : `${Math.round(sec)}s`;
};
const nextTreeRails = (rails, branch) => [...rails, branch === 'mid'];
const treeLead = (rails, branch) => `${rails.map(on => (on ? '│ ' : '  ')).join('')}${branch === 'mid' ? '├─ ' : '└─ '}`;
// ── Primitives ───────────────────────────────────────────────────────
function TreeRow({ branch, children, rails = [], stemColor, stemDim = true, t }) {
    const lead = treeLead(rails, branch);
    return (_jsxs(Box, { children: [_jsx(NoSelect, { flexShrink: 0, fromLeftEdge: true, width: lead.length, children: _jsx(Text, { color: stemColor ?? t.color.dim, dim: stemDim, children: lead }) }), _jsx(Box, { flexDirection: "column", flexGrow: 1, children: children })] }));
}
function TreeTextRow({ branch, color, content, dimColor, rails = [], t, wrap = 'wrap-trim' }) {
    const text = dimColor ? (_jsx(Text, { color: color, dim: true, wrap: wrap, children: content })) : (_jsx(Text, { color: color, wrap: wrap, children: content }));
    return (_jsx(TreeRow, { branch: branch, rails: rails, t: t, children: text }));
}
function TreeNode({ branch, children, header, open, rails = [], stemColor, stemDim, t }) {
    return (_jsxs(Box, { flexDirection: "column", children: [_jsx(TreeRow, { branch: branch, rails: rails, stemColor: stemColor, stemDim: stemDim, t: t, children: header }), open ? children?.(nextTreeRails(rails, branch)) : null] }));
}
export function Spinner({ color, variant = 'think' }) {
    const spin = useMemo(() => {
        const raw = spinners[pick(variant === 'tool' ? TOOL : THINK)];
        return { ...raw, frames: raw.frames.map(f => [...f][0] ?? '⠀') };
    }, [variant]);
    const [frame, setFrame] = useState(0);
    useEffect(() => {
        setFrame(0);
    }, [spin]);
    useEffect(() => {
        const id = setInterval(() => setFrame(f => (f + 1) % spin.frames.length), spin.interval);
        return () => clearInterval(id);
    }, [spin]);
    return _jsx(Text, { color: color, children: spin.frames[frame] });
}
function Detail({ branch = 'last', color, content, dimColor, rails = [], t }) {
    return _jsx(TreeTextRow, { branch: branch, color: color, content: content, dimColor: dimColor, rails: rails, t: t });
}
function StreamCursor({ color, dimColor, streaming = false, visible = false }) {
    const [on, setOn] = useState(true);
    useEffect(() => {
        if (!visible || !streaming) {
            setOn(true);
            return;
        }
        const id = setInterval(() => setOn(v => !v), 420);
        return () => clearInterval(id);
    }, [streaming, visible]);
    if (!visible) {
        return null;
    }
    return dimColor ? (_jsx(Text, { color: color, dim: true, children: streaming && on ? '▍' : ' ' })) : (_jsx(Text, { color: color, children: streaming && on ? '▍' : ' ' }));
}
function Chevron({ count, onClick, open, suffix, t, title, tone = 'dim' }) {
    const color = tone === 'error' ? t.color.error : tone === 'warn' ? t.color.warn : t.color.dim;
    return (_jsx(Box, { onClick: (e) => onClick(!!e?.shiftKey || !!e?.ctrlKey), children: _jsxs(Text, { color: color, dim: tone === 'dim', children: [_jsx(Text, { color: t.color.amber, children: open ? '▾ ' : '▸ ' }), title, typeof count === 'number' ? ` (${count})` : '', suffix ? (_jsxs(Text, { color: t.color.statusFg, dim: true, children: ['  ', suffix] })) : null] }) }));
}
function heatColor(node, peak, theme) {
    const palette = [theme.color.bronze, theme.color.amber, theme.color.gold, theme.color.warn, theme.color.error];
    const idx = hotnessBucket(node.aggregate.hotness, peak, palette.length);
    // Below the median bucket we keep the default dim stem so cool branches
    // fade into the chrome — only "hot" branches draw the eye.
    if (idx < 2) {
        return undefined;
    }
    return palette[idx];
}
function SubagentAccordion({ branch, expanded, node, peak, rails = [], t }) {
    const [open, setOpen] = useState(expanded);
    const [deep, setDeep] = useState(expanded);
    const [openThinking, setOpenThinking] = useState(expanded);
    const [openTools, setOpenTools] = useState(expanded);
    const [openNotes, setOpenNotes] = useState(expanded);
    const [openKids, setOpenKids] = useState(expanded);
    useEffect(() => {
        if (!expanded) {
            return;
        }
        setOpen(true);
        setDeep(true);
        setOpenThinking(true);
        setOpenTools(true);
        setOpenNotes(true);
        setOpenKids(true);
    }, [expanded]);
    const expandAll = () => {
        setOpen(true);
        setDeep(true);
        setOpenThinking(true);
        setOpenTools(true);
        setOpenNotes(true);
        setOpenKids(true);
    };
    const item = node.item;
    const children = node.children;
    const aggregate = node.aggregate;
    const statusTone = item.status === 'failed' ? 'error' : item.status === 'interrupted' ? 'warn' : 'dim';
    const prefix = item.taskCount > 1 ? `[${item.index + 1}/${item.taskCount}] ` : '';
    const goalLabel = item.goal || `Subagent ${item.index + 1}`;
    const title = `${prefix}${open ? goalLabel : compactPreview(goalLabel, 60)}`;
    const summary = compactPreview((item.summary || '').replace(/\s+/g, ' ').trim(), 72);
    // Suffix packs branch rollup: status · elapsed · per-branch tool/agent/token/cost.
    // Emphasises the numbers the user can't easily eyeball from a flat list.
    const statusLabel = item.status === 'queued' ? 'queued' : item.status === 'running' ? 'running' : String(item.status);
    const rollupBits = [statusLabel];
    if (item.durationSeconds) {
        rollupBits.push(fmtElapsed(item.durationSeconds * 1000));
    }
    const localTools = item.toolCount ?? 0;
    const subtreeTools = aggregate.totalTools - localTools;
    if (localTools > 0) {
        rollupBits.push(`${localTools} tool${localTools === 1 ? '' : 's'}`);
    }
    const localTokens = (item.inputTokens ?? 0) + (item.outputTokens ?? 0);
    if (localTokens > 0) {
        rollupBits.push(`${fmtTokens(localTokens)} tok`);
    }
    const localCost = item.costUsd ?? 0;
    if (localCost > 0) {
        rollupBits.push(fmtCost(localCost));
    }
    const filesLocal = (item.filesWritten?.length ?? 0) + (item.filesRead?.length ?? 0);
    if (filesLocal > 0) {
        rollupBits.push(`⎘${filesLocal}`);
    }
    if (children.length > 0) {
        rollupBits.push(`${aggregate.descendantCount}↓`);
        if (subtreeTools > 0) {
            rollupBits.push(`+${subtreeTools}t sub`);
        }
        const subCost = aggregate.costUsd - localCost;
        if (subCost >= 0.01) {
            rollupBits.push(`+${fmtCost(subCost)} sub`);
        }
        if (aggregate.activeCount > 0 && item.status !== 'running') {
            rollupBits.push(`⚡${aggregate.activeCount}`);
        }
    }
    const suffix = rollupBits.join(' · ');
    const thinkingText = item.thinking.join('\n');
    const hasThinking = Boolean(thinkingText);
    const hasTools = item.tools.length > 0;
    const noteRows = [...(summary ? [summary] : []), ...item.notes];
    const hasNotes = noteRows.length > 0;
    // `showChildren` only seeds the recursive `expanded` prop for nested
    // subagents — it MUST NOT be OR-ed into the local section toggles, or
    // expand-all permanently locks the inner chevrons open.
    const showChildren = expanded || deep;
    const noteColor = statusTone === 'error' ? t.color.error : statusTone === 'warn' ? t.color.warn : t.color.dim;
    const sections = [];
    if (hasThinking) {
        sections.push({
            header: (_jsx(Chevron, { count: item.thinking.length, onClick: shift => {
                    if (shift) {
                        expandAll();
                    }
                    else {
                        setOpenThinking(v => !v);
                    }
                }, open: openThinking, t: t, title: "Thinking" })),
            key: 'thinking',
            open: openThinking,
            render: childRails => (_jsx(Thinking, { active: item.status === 'running', branch: "last", mode: "full", rails: childRails, reasoning: thinkingText, streaming: item.status === 'running', t: t }))
        });
    }
    if (hasTools) {
        sections.push({
            header: (_jsx(Chevron, { count: item.tools.length, onClick: shift => {
                    if (shift) {
                        expandAll();
                    }
                    else {
                        setOpenTools(v => !v);
                    }
                }, open: openTools, t: t, title: "Tool calls" })),
            key: 'tools',
            open: openTools,
            render: childRails => (_jsx(Box, { flexDirection: "column", children: item.tools.map((line, index) => (_jsx(TreeTextRow, { branch: index === item.tools.length - 1 ? 'last' : 'mid', color: t.color.cornsilk, content: _jsxs(_Fragment, { children: [_jsx(Text, { color: t.color.amber, children: "\u25CF " }), line] }), rails: childRails, t: t }, `${item.id}-tool-${index}`))) }))
        });
    }
    if (hasNotes) {
        sections.push({
            header: (_jsx(Chevron, { count: noteRows.length, onClick: shift => {
                    if (shift) {
                        expandAll();
                    }
                    else {
                        setOpenNotes(v => !v);
                    }
                }, open: openNotes, t: t, title: "Progress", tone: statusTone })),
            key: 'notes',
            open: openNotes,
            render: childRails => (_jsx(Box, { flexDirection: "column", children: noteRows.map((line, index) => (_jsx(TreeTextRow, { branch: index === noteRows.length - 1 ? 'last' : 'mid', color: noteColor, content: line, dimColor: statusTone === 'dim', rails: childRails, t: t }, `${item.id}-note-${index}`))) }))
        });
    }
    if (children.length > 0) {
        // Nested grandchildren — rendered recursively via SubagentAccordion,
        // sharing the same keybindings / expand semantics as top-level nodes.
        sections.push({
            header: (_jsx(Chevron, { count: children.length, onClick: shift => {
                    if (shift) {
                        expandAll();
                    }
                    else {
                        setOpenKids(v => !v);
                    }
                }, open: openKids, suffix: `d${item.depth + 1} · ${aggregate.descendantCount} total`, t: t, title: "Spawned" })),
            key: 'subagents',
            open: openKids,
            render: childRails => (_jsx(Box, { flexDirection: "column", children: children.map((child, i) => (_jsx(SubagentAccordion, { branch: i === children.length - 1 ? 'last' : 'mid', expanded: expanded || deep, node: child, peak: peak, rails: childRails, t: t }, child.item.id))) }))
        });
    }
    // Heatmap: amber→error gradient on the stem when this branch is "hot"
    // (high tools/sec) relative to the whole tree's peak.
    const stem = heatColor(node, peak, t);
    return (_jsx(TreeNode, { branch: branch, header: _jsx(Chevron, { onClick: shift => {
                if (shift) {
                    expandAll();
                    return;
                }
                setOpen(v => {
                    if (!v) {
                        setDeep(false);
                    }
                    return !v;
                });
            }, open: open, suffix: suffix, t: t, title: title, tone: statusTone }), open: open, rails: rails, stemColor: stem, stemDim: stem == null, t: t, children: childRails => (_jsx(Box, { flexDirection: "column", children: sections.map((section, index) => (_jsx(TreeNode, { branch: index === sections.length - 1 ? 'last' : 'mid', header: section.header, open: section.open, rails: childRails, t: t, children: section.render }, `${item.id}-${section.key}`))) })) }));
}
// ── Thinking ─────────────────────────────────────────────────────────
export const Thinking = memo(function Thinking({ active = false, branch = 'last', mode = 'truncated', rails = [], reasoning, streaming = false, t }) {
    const preview = useMemo(() => thinkingPreview(reasoning, mode, THINKING_COT_MAX), [mode, reasoning]);
    const lines = useMemo(() => preview.split('\n').map(line => line.replace(/\t/g, '  ')), [preview]);
    if (!preview && !active) {
        return null;
    }
    return (_jsx(TreeRow, { branch: branch, rails: rails, t: t, children: _jsx(Box, { flexDirection: "column", flexGrow: 1, children: preview ? (mode === 'full' ? (lines.map((line, index) => (_jsxs(Text, { color: t.color.dim, dim: true, wrap: "wrap-trim", children: [line || ' ', index === lines.length - 1 ? (_jsx(StreamCursor, { color: t.color.dim, dimColor: true, streaming: streaming, visible: active })) : null] }, index)))) : (_jsxs(Text, { color: t.color.dim, dim: true, wrap: "truncate-end", children: [preview, _jsx(StreamCursor, { color: t.color.dim, dimColor: true, streaming: streaming, visible: active })] }))) : (_jsx(Text, { color: t.color.dim, dim: true, children: _jsx(StreamCursor, { color: t.color.dim, dimColor: true, streaming: streaming, visible: active }) })) }) }));
});
export const ToolTrail = memo(function ToolTrail({ busy = false, detailsMode = 'collapsed', outcome = '', reasoningActive = false, reasoning = '', reasoningTokens, reasoningStreaming = false, sections, subagents = [], t, tools = [], toolTokens, trail = [], activity = [] }) {
    const visible = useMemo(() => ({
        thinking: sectionMode('thinking', detailsMode, sections),
        tools: sectionMode('tools', detailsMode, sections),
        subagents: sectionMode('subagents', detailsMode, sections),
        activity: sectionMode('activity', detailsMode, sections)
    }), [detailsMode, sections]);
    const [now, setNow] = useState(() => Date.now());
    // Local toggles own the open state once mounted.  Init from the resolved
    // section visibility so default-expanded sections (thinking/tools) render
    // open on first paint; the useEffect below re-syncs when the user mutates
    // visibility at runtime via /details.  NEVER OR these against
    // `visible.X === 'expanded'` at render time — that locks the panel open
    // and silently breaks manual chevron clicks for default-expanded
    // sections (regression caught after #14968).
    const [openThinking, setOpenThinking] = useState(visible.thinking === 'expanded');
    const [openTools, setOpenTools] = useState(visible.tools === 'expanded');
    const [openSubagents, setOpenSubagents] = useState(visible.subagents === 'expanded');
    const [deepSubagents, setDeepSubagents] = useState(visible.subagents === 'expanded');
    const [openMeta, setOpenMeta] = useState(visible.activity === 'expanded');
    useEffect(() => {
        if (!tools.length || (visible.tools !== 'expanded' && !openTools)) {
            return;
        }
        const id = setInterval(() => setNow(Date.now()), 500);
        return () => clearInterval(id);
    }, [openTools, tools.length, visible.tools]);
    useEffect(() => {
        setOpenThinking(visible.thinking === 'expanded');
        setOpenTools(visible.tools === 'expanded');
        setOpenSubagents(visible.subagents === 'expanded');
        setOpenMeta(visible.activity === 'expanded');
    }, [visible]);
    const cot = useMemo(() => thinkingPreview(reasoning, 'full', THINKING_COT_MAX), [reasoning]);
    // Spawn-tree derivations must live above any early return so React's
    // rules-of-hooks sees a stable call order.  Cheap O(N) builds memoised
    // by subagent-list identity.
    const spawnTree = useMemo(() => buildSubagentTree(subagents), [subagents]);
    const spawnPeak = useMemo(() => peakHotness(spawnTree), [spawnTree]);
    const spawnTotals = useMemo(() => treeTotals(spawnTree), [spawnTree]);
    const spawnWidths = useMemo(() => widthByDepth(spawnTree), [spawnTree]);
    const spawnSpark = useMemo(() => sparkline(spawnWidths), [spawnWidths]);
    const spawnSummaryLabel = useMemo(() => formatSpawnSummary(spawnTotals), [spawnTotals]);
    if (!busy &&
        !trail.length &&
        !tools.length &&
        !subagents.length &&
        !activity.length &&
        !cot &&
        !reasoningActive &&
        !outcome) {
        return null;
    }
    // ── Build groups + meta ────────────────────────────────────────
    const groups = [];
    const meta = [];
    const pushDetail = (row) => (groups.at(-1)?.details ?? meta).push(row);
    for (const [i, line] of trail.entries()) {
        const parsed = parseToolTrailResultLine(line);
        if (parsed) {
            groups.push({
                color: parsed.mark === '✗' ? t.color.error : t.color.cornsilk,
                content: parsed.detail ? parsed.call : `${parsed.call} ${parsed.mark}`,
                details: [],
                key: `tr-${i}`,
                label: parsed.call
            });
            if (parsed.detail) {
                pushDetail({
                    color: parsed.mark === '✗' ? t.color.error : t.color.dim,
                    content: parsed.detail,
                    dimColor: parsed.mark !== '✗',
                    key: `tr-${i}-d`
                });
            }
            continue;
        }
        if (line.startsWith('drafting ')) {
            const label = toolTrailLabel(line.slice(9).replace(/…$/, '').trim());
            groups.push({
                color: t.color.cornsilk,
                content: label,
                details: [{ color: t.color.dim, content: 'drafting...', dimColor: true, key: `tr-${i}-d` }],
                key: `tr-${i}`,
                label
            });
            continue;
        }
        if (line === 'analyzing tool output…') {
            pushDetail({
                color: t.color.dim,
                dimColor: true,
                key: `tr-${i}`,
                content: groups.length ? (_jsxs(_Fragment, { children: [_jsx(Spinner, { color: t.color.amber, variant: "think" }), " ", line] })) : (line)
            });
            continue;
        }
        meta.push({ color: t.color.dim, content: line, dimColor: true, key: `tr-${i}` });
    }
    for (const tool of tools) {
        const label = formatToolCall(tool.name, tool.context || '');
        groups.push({
            color: t.color.cornsilk,
            key: tool.id,
            label,
            details: [],
            content: (_jsxs(_Fragment, { children: [_jsx(Spinner, { color: t.color.amber, variant: "tool" }), " ", label, tool.startedAt ? ` (${fmtElapsed(now - tool.startedAt)})` : ''] }))
        });
    }
    for (const item of activity.slice(-4)) {
        const glyph = item.tone === 'error' ? '✗' : item.tone === 'warn' ? '!' : '·';
        const color = item.tone === 'error' ? t.color.error : item.tone === 'warn' ? t.color.warn : t.color.dim;
        meta.push({ color, content: `${glyph} ${item.text}`, dimColor: item.tone === 'info', key: `a-${item.id}` });
    }
    // ── Derived ────────────────────────────────────────────────────
    const hasTools = groups.length > 0;
    const hasSubagents = subagents.length > 0;
    const hasMeta = meta.length > 0;
    const hasThinking = !!cot || reasoningActive || busy;
    const thinkingLive = reasoningActive || reasoningStreaming;
    const tokenCount = reasoningTokens && reasoningTokens > 0 ? reasoningTokens : reasoning ? estimateTokensRough(reasoning) : 0;
    const toolTokenCount = toolTokens ?? 0;
    const totalTokenCount = tokenCount + toolTokenCount;
    const thinkingTokensLabel = tokenCount > 0 ? `~${fmtK(tokenCount)} tokens` : null;
    const toolTokensLabel = toolTokens !== undefined && toolTokens > 0 ? `~${fmtK(toolTokens)} tokens` : undefined;
    const totalTokensLabel = tokenCount > 0 && toolTokenCount > 0 ? `~${fmtK(totalTokenCount)} total` : null;
    const delegateGroups = groups.filter(g => g.label.startsWith('Delegate Task'));
    const inlineDelegateKey = hasSubagents && delegateGroups.length === 1 ? delegateGroups[0].key : null;
    // ── Backstop: floating alerts when every panel is hidden ─────────
    //
    // Per-section overrides win over the global details_mode (they're computed
    // by sectionMode), so we only collapse to nothing when EVERY section is
    // resolved to hidden — that way `details_mode: hidden` + `sections.tools:
    // expanded` still renders the tools panel.  When all panels are hidden
    // AND ambient errors/warnings exist, surface them as a compact inline
    // backstop so quiet-mode users aren't blind to failures.
    const allHidden = visible.thinking === 'hidden' &&
        visible.tools === 'hidden' &&
        visible.subagents === 'hidden' &&
        visible.activity === 'hidden';
    if (allHidden) {
        const alerts = activity.filter(i => i.tone !== 'info').slice(-2);
        return alerts.length ? (_jsx(Box, { flexDirection: "column", children: alerts.map(i => (_jsxs(Text, { color: i.tone === 'error' ? t.color.error : t.color.warn, children: [i.tone === 'error' ? '✗' : '!', " ", i.text] }, `ha-${i.id}`))) })) : null;
    }
    // ── Tree render fragments ──────────────────────────────────────
    //
    // Shift+click on any chevron expands every NON-hidden section at once —
    // hidden sections stay hidden so the override is honoured.
    const expandAll = () => {
        if (visible.thinking !== 'hidden')
            setOpenThinking(true);
        if (visible.tools !== 'hidden')
            setOpenTools(true);
        if (visible.subagents !== 'hidden') {
            setOpenSubagents(true);
            setDeepSubagents(true);
        }
        if (visible.activity !== 'hidden')
            setOpenMeta(true);
    };
    const metaTone = activity.some(i => i.tone === 'error')
        ? 'error'
        : activity.some(i => i.tone === 'warn')
            ? 'warn'
            : 'dim';
    const renderSubagentList = (rails) => (_jsx(Box, { flexDirection: "column", children: spawnTree.map((node, index) => (_jsx(SubagentAccordion, { branch: index === spawnTree.length - 1 ? 'last' : 'mid', expanded: visible.subagents === 'expanded' || deepSubagents, node: node, peak: spawnPeak, rails: rails, t: t }, node.item.id))) }));
    const panels = [];
    if (hasThinking && visible.thinking !== 'hidden') {
        panels.push({
            header: (_jsx(Box, { onClick: (e) => {
                    if (e?.shiftKey || e?.ctrlKey) {
                        expandAll();
                    }
                    else {
                        setOpenThinking(v => !v);
                    }
                }, children: _jsxs(Text, { color: t.color.dim, dim: !thinkingLive, children: [_jsx(Text, { color: t.color.amber, children: openThinking ? '▾ ' : '▸ ' }), thinkingLive ? (_jsx(Text, { bold: true, color: t.color.cornsilk, children: "Thinking" })) : (_jsx(Text, { color: t.color.dim, dim: true, children: "Thinking" })), thinkingTokensLabel ? (_jsxs(Text, { color: t.color.statusFg, dim: true, children: ['  ', thinkingTokensLabel] })) : null] }) })),
            key: 'thinking',
            open: openThinking,
            render: rails => (_jsx(Thinking, { active: reasoningActive, branch: "last", mode: "full", rails: rails, reasoning: busy ? reasoning : cot, streaming: busy && reasoningStreaming, t: t }))
        });
    }
    if (hasTools && visible.tools !== 'hidden') {
        panels.push({
            header: (_jsx(Chevron, { count: groups.length, onClick: shift => {
                    if (shift) {
                        expandAll();
                    }
                    else {
                        setOpenTools(v => !v);
                    }
                }, open: openTools, suffix: toolTokensLabel, t: t, title: "Tool calls" })),
            key: 'tools',
            open: openTools,
            render: rails => (_jsx(Box, { flexDirection: "column", children: groups.map((group, index) => {
                    const branch = index === groups.length - 1 ? 'last' : 'mid';
                    const childRails = nextTreeRails(rails, branch);
                    const hasInlineSubagents = inlineDelegateKey === group.key;
                    return (_jsxs(Box, { flexDirection: "column", children: [_jsx(TreeTextRow, { branch: branch, color: group.color, content: _jsxs(_Fragment, { children: [_jsx(Text, { color: t.color.amber, children: "\u25CF " }), group.content] }), rails: rails, t: t }), group.details.map((detail, detailIndex) => (_createElement(Detail, { ...detail, branch: detailIndex === group.details.length - 1 && !hasInlineSubagents ? 'last' : 'mid', key: detail.key, rails: childRails, t: t }))), hasInlineSubagents ? renderSubagentList(childRails) : null] }, group.key));
                }) }))
        });
    }
    if (hasSubagents && !inlineDelegateKey && visible.subagents !== 'hidden') {
        // Spark + summary give a one-line read on the branch shape before
        // opening the subtree.  `/agents` opens the full-screen audit overlay.
        const suffix = spawnSpark ? `${spawnSummaryLabel}  ${spawnSpark}  (/agents)` : `${spawnSummaryLabel}  (/agents)`;
        panels.push({
            header: (_jsx(Chevron, { count: spawnTotals.descendantCount, onClick: shift => {
                    if (shift) {
                        expandAll();
                        setDeepSubagents(true);
                    }
                    else {
                        setOpenSubagents(v => !v);
                        setDeepSubagents(false);
                    }
                }, open: openSubagents, suffix: suffix, t: t, title: "Spawn tree" })),
            key: 'subagents',
            open: openSubagents,
            render: renderSubagentList
        });
    }
    if (hasMeta && visible.activity !== 'hidden') {
        panels.push({
            header: (_jsx(Chevron, { count: meta.length, onClick: shift => {
                    if (shift) {
                        expandAll();
                    }
                    else {
                        setOpenMeta(v => !v);
                    }
                }, open: openMeta, t: t, title: "Activity", tone: metaTone })),
            key: 'meta',
            open: openMeta,
            render: rails => (_jsx(Box, { flexDirection: "column", children: meta.map((row, index) => (_jsx(TreeTextRow, { branch: index === meta.length - 1 ? 'last' : 'mid', color: row.color, content: row.content, dimColor: row.dimColor, rails: rails, t: t }, row.key))) }))
        });
    }
    const topCount = panels.length + (totalTokensLabel ? 1 : 0);
    return (_jsxs(Box, { flexDirection: "column", children: [panels.map((panel, index) => (_jsx(TreeNode, { branch: index === topCount - 1 ? 'last' : 'mid', header: panel.header, open: panel.open, t: t, children: panel.render }, panel.key))), totalTokensLabel ? (_jsx(TreeTextRow, { branch: "last", color: t.color.statusFg, content: _jsxs(_Fragment, { children: [_jsx(Text, { color: t.color.amber, children: "\u03A3 " }), totalTokensLabel] }), dimColor: true, t: t })) : null, outcome ? (_jsx(Box, { marginTop: 1, children: _jsxs(Text, { color: t.color.dim, dim: true, children: ["\u00B7 ", outcome] }) })) : null] }));
});
