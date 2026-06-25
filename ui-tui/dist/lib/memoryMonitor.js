import { performHeapDump } from './memory.js';
const GB = 1024 ** 3;
export function startMemoryMonitor({ criticalBytes = 2.5 * GB, highBytes = 1.5 * GB, intervalMs = 10_000, onCritical, onHigh } = {}) {
    const dumped = new Set();
    const tick = async () => {
        const { heapUsed, rss } = process.memoryUsage();
        const level = heapUsed >= criticalBytes ? 'critical' : heapUsed >= highBytes ? 'high' : 'normal';
        if (level === 'normal') {
            return void dumped.clear();
        }
        if (dumped.has(level)) {
            return;
        }
        dumped.add(level);
        const dump = await performHeapDump(level === 'critical' ? 'auto-critical' : 'auto-high').catch(() => null);
        const snap = { heapUsed, level, rss };
        (level === 'critical' ? onCritical : onHigh)?.(snap, dump);
    };
    const handle = setInterval(() => void tick(), intervalMs);
    handle.unref?.();
    return () => clearInterval(handle);
}
