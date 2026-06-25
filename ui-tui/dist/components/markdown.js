import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { Box, Link, Text } from '@hermes/ink';
import { memo, useMemo } from 'react';
import { ensureEmojiPresentation } from '../lib/emoji.js';
import { highlightLine, isHighlightable } from '../lib/syntax.js';
const FENCE_RE = /^\s*(`{3,}|~{3,})(.*)$/;
const FENCE_CLOSE_RE = /^\s*(`{3,}|~{3,})\s*$/;
const HR_RE = /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/;
const HEADING_RE = /^\s{0,3}(#{1,6})\s+(.*?)(?:\s+#+\s*)?$/;
const SETEXT_RE = /^\s{0,3}(=+|-+)\s*$/;
const FOOTNOTE_RE = /^\[\^([^\]]+)\]:\s*(.*)$/;
const DEF_RE = /^\s*:\s+(.+)$/;
const BULLET_RE = /^(\s*)[-+*]\s+(.*)$/;
const TASK_RE = /^\[( |x|X)\]\s+(.*)$/;
const NUMBERED_RE = /^(\s*)(\d+)[.)]\s+(.*)$/;
const QUOTE_RE = /^\s*(?:>\s*)+/;
const TABLE_DIVIDER_CELL_RE = /^:?-{3,}:?$/;
const MD_URL_RE = '((?:[^\\s()]|\\([^\\s()]*\\))+?)';
export const MEDIA_LINE_RE = /^\s*[`"']?MEDIA:\s*(\S+?)[`"']?\s*$/;
export const AUDIO_DIRECTIVE_RE = /^\s*\[\[audio_as_voice\]\]\s*$/;
// Inline markdown tokens, in priority order. The outer regex picks the
// leftmost match at each position, preferring earlier alternatives on tie —
// so `**` must come before `*`, `__` before `_`, etc. Each pattern owns its
// own capture groups; MdInline dispatches on which group matched.
//
// Subscript (`~x~`) is restricted to short alphanumeric runs so prose like
// `thing ~! more ~?` from Kimi / Qwen / GLM (kaomoji-style decorators)
// doesn't pair up the first `~` with the next one on the line and swallow
// the text between them as a dim `_`-prefixed span.
export const INLINE_RE = new RegExp([
    `!\\[(.*?)\\]\\(${MD_URL_RE}\\)`, // 1,2  image
    `\\[(.+?)\\]\\(${MD_URL_RE}\\)`, // 3,4  link
    `<((?:https?:\\/\\/|mailto:)[^>\\s]+|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,})>`, // 5   autolink
    `~~(.+?)~~`, // 6    strike
    `\`([^\\\`]+)\``, // 7    code
    `\\*\\*(.+?)\\*\\*`, // 8    bold *
    `(?<!\\w)__(.+?)__(?!\\w)`, // 9    bold _
    `\\*(.+?)\\*`, // 10   italic *
    `(?<!\\w)_(.+?)_(?!\\w)`, // 11   italic _
    `==(.+?)==`, // 12   highlight
    `\\[\\^([^\\]]+)\\]`, // 13   footnote ref
    `\\^([^^\\s][^^]*?)\\^`, // 14   superscript
    `~([A-Za-z0-9]{1,8})~`, // 15   subscript
    `https?:\\/\\/[^\\s<]+` //  16   bare URL
].join('|'), 'g');
const indentDepth = (s) => Math.floor(s.replace(/\t/g, '  ').length / 2);
const splitRow = (row) => row
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map(c => c.trim());
const isTableDivider = (row) => {
    const cells = splitRow(row);
    return cells.length > 1 && cells.every(c => TABLE_DIVIDER_CELL_RE.test(c));
};
const autolinkUrl = (raw) => raw.startsWith('mailto:') || raw.startsWith('http') || !raw.includes('@') ? raw : `mailto:${raw}`;
const renderAutolink = (k, t, raw) => (_jsx(Link, { url: autolinkUrl(raw), children: _jsx(Text, { color: t.color.amber, underline: true, children: raw.replace(/^mailto:/, '') }) }, k));
export const stripInlineMarkup = (v) => v
    .replace(/!\[(.*?)\]\(((?:[^\s()]|\([^\s()]*\))+?)\)/g, '[image: $1] $2')
    .replace(/\[(.+?)\]\(((?:[^\s()]|\([^\s()]*\))+?)\)/g, '$1')
    .replace(/<((?:https?:\/\/|mailto:)[^>\s]+|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})>/g, '$1')
    .replace(/~~(.+?)~~/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/(?<!\w)__(.+?)__(?!\w)/g, '$1')
    .replace(/\*(.+?)\*/g, '$1')
    .replace(/(?<!\w)_(.+?)_(?!\w)/g, '$1')
    .replace(/==(.+?)==/g, '$1')
    .replace(/\[\^([^\]]+)\]/g, '[$1]')
    .replace(/\^([^^\s][^^]*?)\^/g, '^$1')
    .replace(/~([A-Za-z0-9]{1,8})~/g, '_$1');
const renderTable = (k, rows, t) => {
    const widths = rows[0].map((_, ci) => Math.max(...rows.map(r => stripInlineMarkup(r[ci] ?? '').length)));
    return (_jsx(Box, { flexDirection: "column", paddingLeft: 2, children: rows.map((row, ri) => (_jsx(Box, { children: widths.map((w, ci) => (_jsxs(Text, { color: ri === 0 ? t.color.amber : undefined, children: [_jsx(MdInline, { t: t, text: row[ci] ?? '' }), ' '.repeat(Math.max(0, w - stripInlineMarkup(row[ci] ?? '').length)), ci < widths.length - 1 ? '  ' : ''] }, ci))) }, ri))) }, k));
};
function MdInline({ t, text }) {
    const parts = [];
    let last = 0;
    for (const m of text.matchAll(INLINE_RE)) {
        const i = m.index ?? 0;
        const k = parts.length;
        if (i > last) {
            parts.push(_jsx(Text, { children: text.slice(last, i) }, k));
        }
        if (m[1] && m[2]) {
            parts.push(_jsxs(Text, { color: t.color.dim, children: ["[image: ", m[1], "] ", m[2]] }, parts.length));
        }
        else if (m[3] && m[4]) {
            parts.push(_jsx(Link, { url: m[4], children: _jsx(Text, { color: t.color.amber, underline: true, children: m[3] }) }, parts.length));
        }
        else if (m[5]) {
            parts.push(renderAutolink(parts.length, t, m[5]));
        }
        else if (m[6]) {
            parts.push(_jsx(Text, { strikethrough: true, children: m[6] }, parts.length));
        }
        else if (m[7]) {
            parts.push(_jsx(Text, { color: t.color.amber, dimColor: true, children: m[7] }, parts.length));
        }
        else if (m[8] ?? m[9]) {
            parts.push(_jsx(Text, { bold: true, children: m[8] ?? m[9] }, parts.length));
        }
        else if (m[10] ?? m[11]) {
            parts.push(_jsx(Text, { italic: true, children: m[10] ?? m[11] }, parts.length));
        }
        else if (m[12]) {
            parts.push(_jsx(Text, { backgroundColor: t.color.diffAdded, color: t.color.diffAddedWord, children: m[12] }, parts.length));
        }
        else if (m[13]) {
            parts.push(_jsxs(Text, { color: t.color.dim, children: ["[", m[13], "]"] }, parts.length));
        }
        else if (m[14]) {
            parts.push(_jsxs(Text, { color: t.color.dim, children: ["^", m[14]] }, parts.length));
        }
        else if (m[15]) {
            parts.push(_jsxs(Text, { color: t.color.dim, children: ["_", m[15]] }, parts.length));
        }
        else if (m[16]) {
            // Bare URL — trim trailing prose punctuation into a sibling text node
            // so `see https://x.com/, which…` keeps the comma outside the link.
            const url = m[16].replace(/[),.;:!?]+$/g, '');
            parts.push(renderAutolink(parts.length, t, url));
            if (url.length < m[16].length) {
                parts.push(_jsx(Text, { children: m[16].slice(url.length) }, parts.length));
            }
        }
        last = i + m[0].length;
    }
    if (last < text.length) {
        parts.push(_jsx(Text, { children: text.slice(last) }, parts.length));
    }
    return _jsx(Text, { children: parts.length ? parts : _jsx(Text, { children: text }) });
}
function MdImpl({ compact, t, text }) {
    const nodes = useMemo(() => {
        const lines = ensureEmojiPresentation(text).split('\n');
        const nodes = [];
        let prevKind = null;
        let i = 0;
        const gap = () => {
            if (nodes.length && prevKind !== 'blank') {
                nodes.push(_jsx(Text, { children: " " }, `gap-${nodes.length}`));
                prevKind = 'blank';
            }
        };
        const start = (kind) => {
            if (prevKind && prevKind !== 'blank' && prevKind !== kind) {
                gap();
            }
            prevKind = kind;
        };
        while (i < lines.length) {
            const line = lines[i];
            const key = nodes.length;
            if (!line.trim()) {
                if (!compact) {
                    gap();
                }
                i++;
                continue;
            }
            if (AUDIO_DIRECTIVE_RE.test(line)) {
                i++;
                continue;
            }
            const media = line.match(MEDIA_LINE_RE)?.[1];
            if (media) {
                start('paragraph');
                nodes.push(_jsxs(Text, { color: t.color.dim, children: ['▸ ', _jsx(Link, { url: /^(?:\/|[a-z]:[\\/])/i.test(media) ? `file://${media}` : media, children: _jsx(Text, { color: t.color.amber, underline: true, children: media }) })] }, key));
                i++;
                continue;
            }
            const fence = line.match(FENCE_RE);
            if (fence) {
                const char = fence[1][0];
                const len = fence[1].length;
                const lang = fence[2].trim().toLowerCase();
                const block = [];
                for (i++; i < lines.length; i++) {
                    const close = lines[i].match(FENCE_CLOSE_RE)?.[1];
                    if (close && close[0] === char && close.length >= len) {
                        break;
                    }
                    block.push(lines[i]);
                }
                if (i < lines.length) {
                    i++;
                }
                if (['md', 'markdown'].includes(lang)) {
                    start('paragraph');
                    nodes.push(_jsx(Md, { compact: compact, t: t, text: block.join('\n') }, key));
                    continue;
                }
                start('code');
                const isDiff = lang === 'diff';
                const highlighted = !isDiff && isHighlightable(lang);
                nodes.push(_jsxs(Box, { flexDirection: "column", paddingLeft: 2, children: [lang && !isDiff && _jsx(Text, { color: t.color.dim, children: '─ ' + lang }), block.map((l, j) => {
                            if (highlighted) {
                                return (_jsx(Text, { children: highlightLine(l, lang, t).map(([color, text], kk) => color ? (_jsx(Text, { color: color, children: text }, kk)) : (_jsx(Text, { children: text }, kk))) }, j));
                            }
                            const add = isDiff && l.startsWith('+');
                            const del = isDiff && l.startsWith('-');
                            const hunk = isDiff && l.startsWith('@@');
                            return (_jsx(Text, { backgroundColor: add ? t.color.diffAdded : del ? t.color.diffRemoved : undefined, color: add ? t.color.diffAddedWord : del ? t.color.diffRemovedWord : hunk ? t.color.dim : undefined, dimColor: isDiff && !add && !del && !hunk && l.startsWith(' '), children: l }, j));
                        })] }, key));
                continue;
            }
            if (line.trim().startsWith('$$')) {
                start('code');
                const block = [];
                for (i++; i < lines.length; i++) {
                    if (lines[i].trim().startsWith('$$')) {
                        i++;
                        break;
                    }
                    block.push(lines[i]);
                }
                nodes.push(_jsxs(Box, { flexDirection: "column", paddingLeft: 2, children: [_jsx(Text, { color: t.color.dim, children: "\u2500 math" }), block.map((l, j) => (_jsx(Text, { color: t.color.amber, children: l }, j)))] }, key));
                continue;
            }
            const heading = line.match(HEADING_RE)?.[2];
            if (heading) {
                start('heading');
                nodes.push(_jsx(Text, { bold: true, color: t.color.amber, children: heading }, key));
                i++;
                continue;
            }
            if (i + 1 < lines.length && SETEXT_RE.test(lines[i + 1])) {
                start('heading');
                nodes.push(_jsx(Text, { bold: true, color: t.color.amber, children: line.trim() }, key));
                i += 2;
                continue;
            }
            if (HR_RE.test(line)) {
                start('rule');
                nodes.push(_jsx(Text, { color: t.color.dim, children: '─'.repeat(36) }, key));
                i++;
                continue;
            }
            const footnote = line.match(FOOTNOTE_RE);
            if (footnote) {
                start('list');
                nodes.push(_jsxs(Text, { color: t.color.dim, children: ["[", footnote[1], "] ", _jsx(MdInline, { t: t, text: footnote[2] ?? '' })] }, key));
                i++;
                while (i < lines.length && /^\s{2,}\S/.test(lines[i])) {
                    nodes.push(_jsx(Box, { paddingLeft: 2, children: _jsx(Text, { color: t.color.dim, children: _jsx(MdInline, { t: t, text: lines[i].trim() }) }) }, `${key}-cont-${i}`));
                    i++;
                }
                continue;
            }
            if (i + 1 < lines.length && DEF_RE.test(lines[i + 1])) {
                start('list');
                nodes.push(_jsx(Text, { bold: true, children: line.trim() }, key));
                i++;
                while (i < lines.length) {
                    const def = lines[i].match(DEF_RE)?.[1];
                    if (!def) {
                        break;
                    }
                    nodes.push(_jsxs(Text, { children: [_jsx(Text, { color: t.color.dim, children: " \u00B7 " }), _jsx(MdInline, { t: t, text: def })] }, `${key}-def-${i}`));
                    i++;
                }
                continue;
            }
            const bullet = line.match(BULLET_RE);
            if (bullet) {
                start('list');
                const task = bullet[2].match(TASK_RE);
                const marker = task ? (task[1].toLowerCase() === 'x' ? '☑' : '☐') : '•';
                nodes.push(_jsxs(Text, { children: [_jsxs(Text, { color: t.color.dim, children: [' '.repeat(indentDepth(bullet[1]) * 2), marker, ' '] }), _jsx(MdInline, { t: t, text: task ? task[2] : bullet[2] })] }, key));
                i++;
                continue;
            }
            const numbered = line.match(NUMBERED_RE);
            if (numbered) {
                start('list');
                nodes.push(_jsxs(Text, { children: [_jsxs(Text, { color: t.color.dim, children: [' '.repeat(indentDepth(numbered[1]) * 2), numbered[2], ".", ' '] }), _jsx(MdInline, { t: t, text: numbered[3] })] }, key));
                i++;
                continue;
            }
            if (QUOTE_RE.test(line)) {
                start('quote');
                const quoteLines = [];
                while (i < lines.length && QUOTE_RE.test(lines[i])) {
                    const prefix = lines[i].match(QUOTE_RE)?.[0] ?? '';
                    quoteLines.push({ depth: (prefix.match(/>/g) ?? []).length, text: lines[i].slice(prefix.length) });
                    i++;
                }
                nodes.push(_jsx(Box, { flexDirection: "column", children: quoteLines.map((ql, qi) => (_jsxs(Text, { color: t.color.dim, children: [' '.repeat(Math.max(0, ql.depth - 1) * 2), '│ ', _jsx(MdInline, { t: t, text: ql.text })] }, qi))) }, key));
                continue;
            }
            if (line.includes('|') && i + 1 < lines.length && isTableDivider(lines[i + 1])) {
                start('table');
                const rows = [splitRow(line)];
                for (i += 2; i < lines.length && lines[i].includes('|') && lines[i].trim(); i++) {
                    rows.push(splitRow(lines[i]));
                }
                nodes.push(renderTable(key, rows, t));
                continue;
            }
            if (/^<\/?details\b/i.test(line)) {
                i++;
                continue;
            }
            const summary = line.match(/^<summary>(.*?)<\/summary>$/i)?.[1];
            if (summary) {
                start('paragraph');
                nodes.push(_jsxs(Text, { color: t.color.dim, children: ["\u25B6 ", summary] }, key));
                i++;
                continue;
            }
            if (/^<\/?[^>]+>$/.test(line.trim())) {
                start('paragraph');
                nodes.push(_jsx(Text, { color: t.color.dim, children: line.trim() }, key));
                i++;
                continue;
            }
            if (line.includes('|') && line.trim().startsWith('|')) {
                start('table');
                const rows = [];
                while (i < lines.length && lines[i].trim().startsWith('|')) {
                    const row = lines[i].trim();
                    if (!/^[|\s:-]+$/.test(row)) {
                        rows.push(splitRow(row));
                    }
                    i++;
                }
                if (rows.length) {
                    nodes.push(renderTable(key, rows, t));
                }
                continue;
            }
            start('paragraph');
            nodes.push(_jsx(MdInline, { t: t, text: line }, key));
            i++;
        }
        return nodes;
    }, [compact, t, text]);
    return _jsx(Box, { flexDirection: "column", children: nodes });
}
export const Md = memo(MdImpl);
