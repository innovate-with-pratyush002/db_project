import Link from 'next/link';
import { ShieldAlert, ArrowRight, Code, CheckCircle, ExternalLink } from 'lucide-react';
import type { Finding } from '@/types/api';

interface RecentFindingsListProps {
  findings: Finding[];
}

export function RecentFindingsList({ findings }: RecentFindingsListProps) {
  const highFindings = findings.slice(0, 5);

  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-xl backdrop-blur-xl">
      <div className="flex items-center justify-between border-b border-slate-800/80 pb-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-severity-high/10 text-severity-high border border-severity-high/20">
            <ShieldAlert className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-base font-bold tracking-tight text-white">
              Critical High-Risk Findings
            </h2>
            <p className="text-xs text-slate-400">
              Top 5 urgent anti-patterns and performance bottlenecks
            </p>
          </div>
        </div>

        <Link
          href="/dashboard/findings"
          className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-semibold text-slate-300 hover:border-slate-600 hover:bg-slate-700 hover:text-white transition"
        >
          <span>All Findings</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      {highFindings.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-12 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-full bg-severity-healthy/10 text-severity-healthy border border-severity-healthy/20">
            <CheckCircle className="h-6 w-6" />
          </div>
          <h3 className="mt-3 text-sm font-bold text-white">No Critical Issues Detected</h3>
          <p className="mt-1 text-xs text-slate-400 max-w-sm">
            All queries in the latest evaluation run passed high-severity thresholds without unindexed scans or N+1 loops.
          </p>
        </div>
      ) : (
        <div className="mt-4 divide-y divide-slate-800/80">
          {highFindings.map((finding) => (
            <Link
              key={finding.id}
              href={`/dashboard/findings/${finding.id}`}
              className="group block py-4 transition hover:bg-slate-800/30 rounded-lg px-2 -mx-2"
            >
              <div className="flex items-start justify-between gap-4">
                <div className="space-y-1.5 flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full bg-severity-high/10 px-2 py-0.5 text-[10px] font-bold text-severity-high border border-severity-high/30">
                      HIGH
                    </span>
                    <span className="font-mono text-[11px] font-semibold text-cyan-400">
                      {finding.finding_type || finding.type}
                    </span>
                    <h3 className="truncate text-sm font-bold text-white group-hover:text-cyan-400 transition-colors">
                      {finding.title}
                    </h3>
                  </div>

                  <p className="text-xs text-slate-400 line-clamp-2 leading-relaxed">
                    {finding.description}
                  </p>

                  <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-500 pt-1">
                    {finding.file_path && (
                      <span className="font-mono flex items-center gap-1 text-slate-400">
                        <Code className="h-3 w-3 text-cyan-400" />
                        {finding.file_path}:{finding.line_number}
                      </span>
                    )}
                    {finding.recommendations && finding.recommendations.length > 0 && (
                      <span className="text-emerald-400 truncate max-w-md">
                        💡 {finding.recommendations[0]}
                      </span>
                    )}
                  </div>
                </div>

                <div className="shrink-0 p-1 text-slate-600 group-hover:text-cyan-400 transition-colors">
                  <ExternalLink className="h-4 w-4" />
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
