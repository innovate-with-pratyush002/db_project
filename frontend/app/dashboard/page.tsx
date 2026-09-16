import Link from 'next/link';
import { Database, Activity, ArrowUpRight, CheckCircle2, ShieldCheck, Zap } from 'lucide-react';
import { fetchDashboardSummary } from '@/lib/server-api';
import { HealthScoreGauge } from '@/components/dashboard/HealthScoreGauge';
import { StatCards } from '@/components/dashboard/StatCards';
import { RecentFindingsList } from '@/components/dashboard/RecentFindingsList';
import { RunAnalysisButton } from '@/components/dashboard/RunAnalysisButton';

export const dynamic = 'force-dynamic';

export default async function DashboardOverviewPage() {
  // Fetch telemetry and findings summary directly on the server
  const data = await fetchDashboardSummary();

  const projectId = data.project?.id || null;
  const projectName = data.project?.name || 'Production Database';
  const dbEngine = data.project?.target_db_type || 'POSTGRESQL';
  const apiKeyPreview = data.project?.api_key_preview || 'dba_prod_****************';

  return (
    <div className="space-y-8">
      {/* Top Header Row with Run New Analysis Action */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-black tracking-tight text-white">
              System Overview
            </h1>
            {data.is_demo_fallback && (
              <span className="rounded-full bg-cyan-500/10 px-2.5 py-0.5 text-[10px] font-semibold text-cyan-400 border border-cyan-500/20">
                Live Preview
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Real-time PostgreSQL query telemetry, anti-pattern detection, and health index for <strong className="text-slate-200">{projectName}</strong>
          </p>
        </div>

        {/* Client Component Button */}
        <RunAnalysisButton projectId={projectId} />
      </div>

      {/* Primary Analytics Section: Health Gauge + Execution Telemetry */}
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Health Score Circular Gauge Card */}
        <HealthScoreGauge
          score={data.health_score}
          lastUpdated={data.latest_run?.completed_at || data.latest_run?.started_at}
        />

        {/* Project Target & Diagnostic Telemetry Card */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-xl backdrop-blur-xl lg:col-span-2 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between border-b border-slate-800/80 pb-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
                  <Database className="h-4 w-4" />
                </div>
                <div>
                  <h2 className="text-sm font-bold tracking-tight text-white">
                    Active Telemetry Profile
                  </h2>
                  <p className="text-[11px] text-slate-400">Target connection & execution status</p>
                </div>
              </div>

              <Link
                href="/dashboard/projects"
                className="flex items-center gap-1 text-xs font-semibold text-cyan-400 hover:text-cyan-300 transition"
              >
                <span>Change Project</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {/* Diagnostics Stats Bar */}
            <div className="mt-6 grid grid-cols-2 sm:grid-cols-4 gap-4 text-center">
              <div className="rounded-xl bg-slate-950/60 p-3.5 border border-slate-800">
                <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Database Type
                </span>
                <div className="mt-1 flex items-center justify-center gap-1.5 font-mono text-xs font-bold text-cyan-400">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                  <span>{dbEngine}</span>
                </div>
              </div>

              <div className="rounded-xl bg-slate-950/60 p-3.5 border border-slate-800">
                <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Pipeline Status
                </span>
                <div className="mt-1">
                  <span className="inline-flex rounded-full bg-severity-healthy/10 px-2.5 py-0.5 text-[11px] font-bold text-severity-healthy border border-severity-healthy/20">
                    {data.latest_run?.status || 'COMPLETED'}
                  </span>
                </div>
              </div>

              <div className="rounded-xl bg-slate-950/60 p-3.5 border border-slate-800">
                <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Queries Analyzed
                </span>
                <p className="mt-1 font-mono text-base font-extrabold text-white">
                  {data.total_queries.toLocaleString()}
                </p>
              </div>

              <div className="rounded-xl bg-slate-950/60 p-3.5 border border-slate-800">
                <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Active Findings
                </span>
                <p className="mt-1 font-mono text-base font-extrabold text-severity-high">
                  {(data.high_risk_count + data.medium_risk_count + data.low_risk_count).toLocaleString()}
                </p>
              </div>
            </div>
          </div>

          {/* Ingest Key & Details Footer */}
          <div className="mt-6 pt-4 border-t border-slate-800/80 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2 font-mono text-[11px] text-slate-400">
              <span className="text-slate-500">API Key:</span>
              <span className="bg-slate-950 px-2.5 py-1 rounded border border-slate-800 text-slate-300">
                {apiKeyPreview}
              </span>
            </div>

            <div className="flex items-center gap-4 text-slate-400 text-[11px]">
              <span className="flex items-center gap-1">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                <span>Zero Query Leakage</span>
              </span>
              <span className="flex items-center gap-1">
                <Zap className="h-3.5 w-3.5 text-cyan-400" />
                <span>Asyncpg & SQLAlchemy Support</span>
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Section 25 Stat Cards: Queries Analyzed, High, Medium, Low, Healthy */}
      <div>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400">
            Query Risk & Performance Breakdown
          </h2>
          <span className="text-xs text-slate-500">Continuous Evaluation</span>
        </div>
        <StatCards
          totalQueries={data.total_queries}
          highRiskCount={data.high_risk_count}
          mediumRiskCount={data.medium_risk_count}
          lowRiskCount={data.low_risk_count}
          healthyCount={data.healthy_count}
        />
      </div>

      {/* Top 5 High-Risk Findings List */}
      <RecentFindingsList findings={data.recent_high_findings} />

      {/* Quick Navigation Footer Cards */}
      <div className="grid gap-4 sm:grid-cols-3 pt-2">
        <Link
          href="/dashboard/analysis"
          className="group flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-4 transition hover:border-slate-700 hover:bg-slate-800/40"
        >
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
              <Activity className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold text-white group-hover:text-cyan-400 transition-colors">
                Analysis History
              </h3>
              <p className="text-[11px] text-slate-400">Inspect past runs & regressions</p>
            </div>
          </div>
          <ArrowUpRight className="h-4 w-4 text-slate-500 group-hover:text-cyan-400 transition-colors" />
        </Link>

        <Link
          href="/dashboard/queries"
          className="group flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-4 transition hover:border-slate-700 hover:bg-slate-800/40"
        >
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-500/10 text-blue-400 border border-blue-500/20">
              <Database className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold text-white group-hover:text-cyan-400 transition-colors">
                Normalized Queries
              </h3>
              <p className="text-[11px] text-slate-400">View slowest SQL fingerprints</p>
            </div>
          </div>
          <ArrowUpRight className="h-4 w-4 text-slate-500 group-hover:text-cyan-400 transition-colors" />
        </Link>

        <Link
          href="/dashboard/findings"
          className="group flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-4 transition hover:border-slate-700 hover:bg-slate-800/40"
        >
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-yellow-500/10 text-yellow-400 border border-yellow-500/20">
              <CheckCircle2 className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold text-white group-hover:text-cyan-400 transition-colors">
                Remediation Actions
              </h3>
              <p className="text-[11px] text-slate-400">Copy indexes & eager load diffs</p>
            </div>
          </div>
          <ArrowUpRight className="h-4 w-4 text-slate-500 group-hover:text-cyan-400 transition-colors" />
        </Link>
      </div>
    </div>
  );
}
