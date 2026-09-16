'use client';

import { useState } from 'react';
import { AnalysisRun } from '@/types/api';
import { ArrowRight, ArrowDownRight, ArrowUpRight, GitCompare, Sparkles, CheckCircle2 } from 'lucide-react';

interface BeforeAfterComparisonProps {
  runs: AnalysisRun[];
}

export function BeforeAfterComparison({ runs }: BeforeAfterComparisonProps) {
  // Sort runs newest to oldest
  const completedRuns = runs.filter((r) => r.status === 'COMPLETED');

  // Default to second run as 'before' (older) and first run as 'after' (newer)
  const defaultBeforeId = completedRuns.length >= 2 ? completedRuns[1].id : completedRuns[0]?.id || '';
  const defaultAfterId = completedRuns[0]?.id || '';

  const [beforeId, setBeforeId] = useState<string>(defaultBeforeId);
  const [afterId, setAfterId] = useState<string>(defaultAfterId);

  const beforeRun = completedRuns.find((r) => r.id === beforeId) || completedRuns[1] || completedRuns[0];
  const afterRun = completedRuns.find((r) => r.id === afterId) || completedRuns[0];

  if (!beforeRun || !afterRun || completedRuns.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6 text-center backdrop-blur">
        <GitCompare className="h-9 w-9 text-slate-600 mx-auto mb-2" />
        <p className="text-sm font-medium text-slate-300">Comparison Data Unavailable</p>
        <p className="text-xs text-slate-500 mt-1">
          Complete at least two analysis runs to generate Before vs. After optimization benchmarks.
        </p>
      </div>
    );
  }

  // Extract metrics
  const beforeQueries = beforeRun.total_queries ?? beforeRun.total_queries_analyzed ?? 0;
  const afterQueries = afterRun.total_queries ?? afterRun.total_queries_analyzed ?? 0;
  const queriesDiff = beforeQueries - afterQueries;
  const queryReductionPct =
    beforeQueries > 0 ? Math.round(((beforeQueries - afterQueries) / beforeQueries) * 100) : 0;

  const beforeScore = Math.round(beforeRun.health_score ?? 0);
  const afterScore = Math.round(afterRun.health_score ?? 0);
  const scoreDiff = afterScore - beforeScore;

  const beforeFindings = beforeRun.findings_count ?? 0;
  const afterFindings = afterRun.findings_count ?? 0;
  const findingsDiff = beforeFindings - afterFindings;
  const findingsReductionPct =
    beforeFindings > 0 ? Math.round(((beforeFindings - afterFindings) / beforeFindings) * 100) : 0;

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg backdrop-blur space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between border-b border-slate-800 pb-4">
        <div className="flex items-center gap-2">
          <GitCompare className="h-5 w-5 text-cyan-400" />
          <div>
            <h2 className="text-base font-semibold text-white">Before vs. After Optimization</h2>
            <p className="text-xs text-slate-400">
              Benchmark query reduction, latency compression, and risk remediation between runs
            </p>
          </div>
        </div>

        {/* Run selector controls */}
        <div className="flex items-center gap-2 text-xs">
          <div className="flex items-center gap-1.5 bg-slate-950 px-2.5 py-1.5 rounded-lg border border-slate-800">
            <span className="text-slate-400 font-medium">Before:</span>
            <select
              value={beforeId}
              onChange={(e) => setBeforeId(e.target.value)}
              className="bg-transparent text-cyan-400 font-mono text-xs outline-none cursor-pointer"
            >
              {completedRuns.map((r, idx) => (
                <option key={`before-${r.id}`} value={r.id} className="bg-slate-900 text-white">
                  Run #{completedRuns.length - idx} ({new Date(r.created_at).toLocaleDateString()})
                </option>
              ))}
            </select>
          </div>

          <ArrowRight className="h-3.5 w-3.5 text-slate-500" />

          <div className="flex items-center gap-1.5 bg-slate-950 px-2.5 py-1.5 rounded-lg border border-slate-800">
            <span className="text-slate-400 font-medium">After:</span>
            <select
              value={afterId}
              onChange={(e) => setAfterId(e.target.value)}
              className="bg-transparent text-emerald-400 font-mono text-xs outline-none cursor-pointer"
            >
              {completedRuns.map((r, idx) => (
                <option key={`after-${r.id}`} value={r.id} className="bg-slate-900 text-white">
                  Run #{completedRuns.length - idx} ({new Date(r.created_at).toLocaleDateString()})
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* Comparison Grid */}
      <div className="grid gap-4 sm:grid-cols-3">
        {/* Metric 1: Total Queries Evaluated */}
        <div className="rounded-lg border border-slate-800/80 bg-slate-950/60 p-4 relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Total Query Volume</span>
            {queriesDiff > 0 ? (
              <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-400 border border-emerald-500/20">
                <ArrowDownRight className="h-3 w-3" />
                {queryReductionPct}% Reduction
              </span>
            ) : queriesDiff < 0 ? (
              <span className="inline-flex items-center gap-0.5 rounded-full bg-rose-500/10 px-2 py-0.5 text-[11px] font-semibold text-rose-400 border border-rose-500/20">
                <ArrowUpRight className="h-3 w-3" />
                +{Math.abs(queryReductionPct)}% Increase
              </span>
            ) : (
              <span className="text-[11px] text-slate-500">Unchanged</span>
            )}
          </div>

          <div className="mt-3 flex items-baseline justify-between">
            <div>
              <span className="text-[10px] uppercase tracking-wider text-slate-500 block">Before</span>
              <span className="text-lg font-bold font-mono text-slate-300">{beforeQueries.toLocaleString()}</span>
            </div>
            <ArrowRight className="h-4 w-4 text-slate-600 mb-1" />
            <div className="text-right">
              <span className="text-[10px] uppercase tracking-wider text-emerald-400/80 block">After</span>
              <span className="text-lg font-bold font-mono text-white">{afterQueries.toLocaleString()}</span>
            </div>
          </div>

          {/* Visual bar */}
          <div className="mt-3 h-1.5 w-full rounded-full bg-slate-800 overflow-hidden flex">
            <div
              className="bg-cyan-500 transition-all duration-500"
              style={{
                width: `${Math.min(
                  100,
                  Math.max(10, Math.round((afterQueries / (beforeQueries || 1)) * 100))
                )}%`,
              }}
            />
          </div>
        </div>

        {/* Metric 2: Health Score Progress */}
        <div className="rounded-lg border border-slate-800/80 bg-slate-950/60 p-4 relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Database Health Score</span>
            {scoreDiff > 0 ? (
              <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-400 border border-emerald-500/20">
                <ArrowUpRight className="h-3 w-3" />
                +{scoreDiff} pts Gain
              </span>
            ) : scoreDiff < 0 ? (
              <span className="inline-flex items-center gap-0.5 rounded-full bg-rose-500/10 px-2 py-0.5 text-[11px] font-semibold text-rose-400 border border-rose-500/20">
                <ArrowDownRight className="h-3 w-3" />
                {scoreDiff} pts Drop
              </span>
            ) : (
              <span className="text-[11px] text-slate-500">Parity</span>
            )}
          </div>

          <div className="mt-3 flex items-baseline justify-between">
            <div>
              <span className="text-[10px] uppercase tracking-wider text-slate-500 block">Before</span>
              <span className="text-lg font-bold font-mono text-slate-300">{beforeScore}/100</span>
            </div>
            <ArrowRight className="h-4 w-4 text-slate-600 mb-1" />
            <div className="text-right">
              <span className="text-[10px] uppercase tracking-wider text-emerald-400/80 block">After</span>
              <span className="text-lg font-bold font-mono text-emerald-400">{afterScore}/100</span>
            </div>
          </div>

          {/* Visual bar */}
          <div className="mt-3 h-1.5 w-full rounded-full bg-slate-800 overflow-hidden flex">
            <div
              className="bg-emerald-400 transition-all duration-500"
              style={{ width: `${Math.min(100, Math.max(0, afterScore))}%` }}
            />
          </div>
        </div>

        {/* Metric 3: Active Vulnerabilities / Findings */}
        <div className="rounded-lg border border-slate-800/80 bg-slate-950/60 p-4 relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Bottlenecks & Anti-Patterns</span>
            {findingsDiff > 0 ? (
              <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-400 border border-emerald-500/20">
                <ArrowDownRight className="h-3 w-3" />
                {findingsReductionPct}% Resolved
              </span>
            ) : findingsDiff < 0 ? (
              <span className="inline-flex items-center gap-0.5 rounded-full bg-rose-500/10 px-2 py-0.5 text-[11px] font-semibold text-rose-400 border border-rose-500/20">
                <ArrowUpRight className="h-3 w-3" />
                +{Math.abs(findingsDiff)} New Issues
              </span>
            ) : (
              <span className="text-[11px] text-slate-500">Unchanged</span>
            )}
          </div>

          <div className="mt-3 flex items-baseline justify-between">
            <div>
              <span className="text-[10px] uppercase tracking-wider text-slate-500 block">Before</span>
              <span className="text-lg font-bold font-mono text-slate-300">{beforeFindings} findings</span>
            </div>
            <ArrowRight className="h-4 w-4 text-slate-600 mb-1" />
            <div className="text-right">
              <span className="text-[10px] uppercase tracking-wider text-emerald-400/80 block">After</span>
              <span className="text-lg font-bold font-mono text-white">{afterFindings} findings</span>
            </div>
          </div>

          {/* Visual bar */}
          <div className="mt-3 h-1.5 w-full rounded-full bg-slate-800 overflow-hidden flex">
            <div
              className={`transition-all duration-500 ${
                afterFindings === 0 ? 'bg-emerald-400' : 'bg-amber-400'
              }`}
              style={{
                width: `${Math.min(
                  100,
                  Math.max(5, Math.round((afterFindings / (beforeFindings || 1)) * 100))
                )}%`,
              }}
            />
          </div>
        </div>
      </div>

      {/* Optimization Summary Highlight Banner */}
      {queriesDiff > 0 || scoreDiff > 0 || findingsDiff > 0 ? (
        <div className="flex items-center gap-3 rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-300">
          <Sparkles className="h-4 w-4 shrink-0 text-emerald-400" />
          <div>
            <span className="font-semibold text-emerald-200">Demonstrated Optimization Gain: </span>
            {queryReductionPct > 0 && `${queryReductionPct}% query load reduction `}
            {scoreDiff > 0 && `with a +${scoreDiff} point health recovery `}
            {findingsDiff > 0 && `and ${findingsDiff} critical anti-pattern(s) resolved.`}
          </div>
        </div>
      ) : (
        <div className="flex items-center gap-3 rounded-lg border border-slate-800 bg-slate-950/40 px-4 py-3 text-xs text-slate-400">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-cyan-400" />
          <span>Select two different runs above to analyze comparative query and health trajectory.</span>
        </div>
      )}
    </div>
  );
}
