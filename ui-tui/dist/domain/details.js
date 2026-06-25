const MODES = ['hidden', 'collapsed', 'expanded'];
export const SECTION_NAMES = ['thinking', 'tools', 'subagents', 'activity'];
// Out-of-the-box per-section defaults — applied when the user hasn't pinned
// an explicit override and layered ABOVE the global details_mode:
//
//   - thinking / tools: expanded — stream open so the turn reads like a
//     live transcript (reasoning + tool calls side by side) instead of a
//     wall of chevrons the user has to click every turn.
//   - activity: hidden — ambient meta (gateway hints, terminal-parity
//     nudges, background notifications) is noise for typical use.  Tool
//     failures still render inline on the failing tool row, and ambient
//     errors/warnings surface via the floating-alert backstop when every
//     panel resolves to hidden.
//   - subagents: not set — falls through to the global details_mode so
//     Spawn trees stay under a chevron until a delegation actually happens.
//
// Opt out of any of these with `display.sections.<name>` in config.yaml
// or at runtime via `/details <name> collapsed|hidden`.
const SECTION_DEFAULTS = {
    thinking: 'expanded',
    tools: 'expanded',
    activity: 'hidden'
};
const THINKING_FALLBACK = {
    collapsed: 'collapsed',
    full: 'expanded',
    truncated: 'collapsed'
};
const norm = (v) => String(v ?? '')
    .trim()
    .toLowerCase();
export const parseDetailsMode = (v) => MODES.find(m => m === norm(v)) ?? null;
export const isSectionName = (v) => typeof v === 'string' && SECTION_NAMES.includes(v);
export const resolveDetailsMode = (d) => parseDetailsMode(d?.details_mode) ?? THINKING_FALLBACK[norm(d?.thinking_mode)] ?? 'collapsed';
// Build SectionVisibility from a free-form blob.  Unknown section names and
// invalid modes are dropped silently — partial overrides are intentional, so
// missing keys fall through to SECTION_DEFAULTS / global at lookup time.
export const resolveSections = (raw) => raw && typeof raw === 'object' && !Array.isArray(raw)
    ? Object.fromEntries(Object.entries(raw)
        .map(([k, v]) => [k, parseDetailsMode(v)])
        .filter(([k, m]) => !!m && isSectionName(k)))
    : {};
// Effective mode for one section: explicit override → SECTION_DEFAULTS → global.
// Single source of truth for "is this section open by default / rendered at all".
export const sectionMode = (name, global, sections) => sections?.[name] ?? SECTION_DEFAULTS[name] ?? global;
export const nextDetailsMode = (m) => MODES[(MODES.indexOf(m) + 1) % MODES.length];
