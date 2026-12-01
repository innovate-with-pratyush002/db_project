import Link from 'next/link';
import {
  Database,
  ShieldCheck,
  Clock,
  Terminal,
  ArrowRight,
  Sparkles,
  Layers,
  CheckCircle2,
  Lock,
} from 'lucide-react';
import { HealthScoreGauge } from '@/components/dashboard/HealthScoreGauge';
import { PublicFindingCard } from '@/components/report/PublicFindingCard';
import type { PublicReportData } from '@/types/api';

function getApiBaseUrl(): string {
  if (typeof window === 'undefined') {
    if (process.env.INTERNAL_API_URL) return process.env.INTERNAL_API_URL.replace(/\/$/, '');
    if (process.env.HOSTNAME === '0.0.0.0' || process.env.NEXT_PUBLIC_API_URL?.includes('localhost:8000')) {
      return 'http://analyzer-api:8000/api/v1';
    }
  }
  return (
    process.env.NEXT_PUBLIC_API_URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    'http://localhost:8000/api/v1'
  ).replace(/\/$/, '');
}

interface ReportPageProps {
  params: Promise<{ runId: string }>;
  searchParams: Promise<{ token?: string }>;
}

async function fetchPublicReport(
  runId: string,
  token?: string
): Promise<{ data: PublicReportData | null; error: string | null }> {
  if (!token || !token.trim()) {
    return { data: null, error: 'missing_token' };
  }

  const cleanToken = token.trim().replace(/ /g, '+');

  try {
    const res = await fetch(
      `${getApiBaseUrl()}/public/report/${encodeURIComponent(runId)}?token=${encodeURIComponent(cleanToken)}`,
      {
        cache: 'no-store',
        headers: {
          Accept: 'application/json',
        },
      }
    );

    if (res.status === 401 || res.status === 403) {
      return { data: null, error: 'expired_or_invalid' };
    }

    if (res.status === 404) {
      return { data: null, error: 'not_found' };
    }

    if (!res.ok) {
      return { data: null, error: 'server_error' };
    }

    const data = (await res.json()) as PublicReportData;
    return { data, error: null };
  } catch {
    return { data: null, error: 'network_error' };
  }
}

export default async function PublicReportPage({
  params,
  searchParams,
}: ReportPageProps) {
  const { runId } = await params;
  const { token } = await searchParams;

  const { data, error } = await fetchPublicReport(runId, token);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 selection:bg-cyan-500 selection:text-white">
      {/* Top Header Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="flex items-center gap-2.5 transition hover:opacity-90"
            >
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-tr from-cyan-600 to-blue-500 shadow-md shadow-cyan-500/20">
                <Database className="h-5 w-5 text-white" />
              </div>
              <span className="text-base font-black tracking-tight text-white">
                db-analyzer
              </span>
            </Link>

            <div className="hidden items-center gap-1.5 rounded-full border border-slate-700/80 bg-slate-900/90 px-3 py-1 text-[11px] font-medium text-slate-300 sm:flex">
              <Lock className="h-3 w-3 text-cyan-400" />
              <span>Public Analysis Report</span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700/80 bg-slate-900/80 px-3.5 py-1.5 text-xs font-semibold text-slate-200 transition hover:border-slate-600 hover:bg-slate-800"
            >
              <span>Sign in</span>
              <ArrowRight className="h-3.5 w-3.5 text-slate-400" />
            </Link>
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-10">
        {error || !data ? (
          /* Friendly Expired / Invalid Token Error View */
          <div className="mx-auto max-w-xl py-12">
            <div className="relative overflow-hidden rounded-3xl border border-slate-800 bg-slate-900/90 p-8 shadow-2xl backdrop-blur-2xl text-center">
              <div className="pointer-events-none absolute -right-16 -top-16 h-48 w-48 rounded-full bg-gradient-to-br from-amber-500/10 to-red-500/10 blur-3xl" />

              <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-amber-500/30 bg-amber-500/10 text-amber-400 shadow-inner">
                <Clock className="h-7 w-7" />
              </div>

              <h1 className="mt-5 text-xl font-bold tracking-tight text-white sm:text-2xl">
                This report link has expired or is invalid
              </h1>

              <p className="mt-3 text-xs leading-relaxed text-slate-400">
                Magic links are cryptographically signed with a 24-hour expiration window to keep your database schema and query telemetry secure.
              </p>

              <div className="mt-6 rounded-2xl border border-slate-800 bg-slate-950 p-4 text-left">
                <div className="flex items-center justify-between text-[11px] font-semibold text-slate-400 border-b border-slate-800/80 pb-2 mb-2.5">
                  <span className="flex items-center gap-1.5">
                    <Terminal className="h-3.5 w-3.5 text-cyan-400" />
                    Generate a new link via CLI
                  </span>
                </div>
                <p className="text-xs text-slate-300 font-medium">
                  Run this command in your project directory:
                </p>
                <div className="mt-2 rounded-lg bg-slate-900/90 px-3.5 py-2 font-mono text-xs font-bold text-cyan-300 border border-slate-800 flex items-center justify-between">
                  <span>db-analyzer start</span>
                </div>
              </div>

              <div className="mt-7 flex flex-col items-center justify-center gap-3 sm:flex-row">
                <Link
                  href="/login"
                  className="w-full sm:w-auto inline-flex items-center justify-center gap-2 rounded-xl bg-cyan-500 px-5 py-2.5 text-xs font-bold text-slate-950 transition hover:bg-cyan-400"
                >
                  <span>Sign in to Dashboard</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
                <Link
                  href="/"
                  className="w-full sm:w-auto inline-flex items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-800/80 px-5 py-2.5 text-xs font-semibold text-slate-300 transition hover:bg-slate-700"
                >
                  <span>Return Home</span>
                </Link>
              </div>
            </div>
          </div>
        ) : (
          /* Successful Report Presentation */
          <div className="space-y-8">
            {/* Top Banner: Run ID and Metadata */}
            <div className="relative overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/90 p-6 shadow-xl backdrop-blur">
              <div className="pointer-events-none absolute -right-16 -top-16 h-40 w-40 rounded-full bg-cyan-500/5 blur-3xl" />

              <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-0.5 text-xs font-bold text-emerald-400">
                      <CheckCircle2 className="h-3 w-3" />
                      <span>{data.status}</span>
                    </span>

                    <span className="rounded-full border border-slate-700 bg-slate-800/80 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-slate-400">
                      Run: {data.run_id.slice(0, 13)}...
                    </span>
                  </div>

                  <h1 className="mt-3 text-xl font-extrabold tracking-tight text-white sm:text-2xl">
                    Database Performance Analysis Report
                  </h1>

                  <p className="mt-1 text-xs text-slate-400">
                    Comprehensive telemetry report generated by{' '}
                    <span className="font-mono text-cyan-400 font-semibold">db-analyzer</span>.
                    {data.completed_at && (
                      <span className="ml-2">
                        Completed {new Date(data.completed_at).toLocaleString()}
                      </span>
                    )}
                  </p>
                </div>

                <div className="flex items-center gap-2 text-xs text-slate-400 self-start sm:self-center">
                  <span className="rounded-xl border border-slate-800 bg-slate-950/80 px-3.5 py-2 font-mono">
                    <span className="text-white font-bold">
                      {data.total_queries_analyzed.toLocaleString()}
                    </span>{' '}
                    queries analyzed
                  </span>
                </div>
              </div>
            </div>

            {/* Health Score & Severity Distribution Grid */}
            <div className="grid gap-6 lg:grid-cols-3">
              {/* Health Score Gauge */}
              <div className="lg:col-span-1">
                <HealthScoreGauge
                  score={data.health_score ?? 100}
                  lastUpdated={data.completed_at || data.started_at}
                />
              </div>

              {/* Severity Metrics Cards */}
              <div className="grid gap-3 sm:grid-cols-2 lg:col-span-2">
                {/* High Severity Card */}
                <div className="rounded-2xl border border-red-900/40 bg-slate-900/80 p-5 shadow-lg backdrop-blur flex flex-col justify-between">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-red-400">
                      High Severity
                    </span>
                    <span className="flex h-2 w-2 rounded-full bg-red-400 shadow-sm shadow-red-500" />
                  </div>
                  <div className="mt-3">
                    <span className="font-mono text-3xl font-black text-white">
                      {data.findings_summary?.HIGH ?? 0}
                    </span>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Critical bottlenecks (N+1 loops, lock risks, table scans)
                    </p>
                  </div>
                </div>

                {/* Medium Severity Card */}
                <div className="rounded-2xl border border-amber-900/40 bg-slate-900/80 p-5 shadow-lg backdrop-blur flex flex-col justify-between">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-amber-400">
                      Medium Severity
                    </span>
                    <span className="flex h-2 w-2 rounded-full bg-amber-400 shadow-sm shadow-amber-500" />
                  </div>
                  <div className="mt-3">
                    <span className="font-mono text-3xl font-black text-white">
                      {data.findings_summary?.MEDIUM ?? 0}
                    </span>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Moderate anti-patterns (missing index candidates, repeated queries)
                    </p>
                  </div>
                </div>

                {/* Low Severity Card */}
                <div className="rounded-2xl border border-blue-900/40 bg-slate-900/80 p-5 shadow-lg backdrop-blur flex flex-col justify-between">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-blue-400">
                      Low Severity
                    </span>
                    <span className="flex h-2 w-2 rounded-full bg-blue-400 shadow-sm shadow-blue-500" />
                  </div>
                  <div className="mt-3">
                    <span className="font-mono text-3xl font-black text-white">
                      {data.findings_summary?.LOW ?? 0}
                    </span>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Minor optimization suggestions & excessive fetches
                    </p>
                  </div>
                </div>

                {/* Healthy Queries Card */}
                <div className="rounded-2xl border border-emerald-900/40 bg-slate-900/80 p-5 shadow-lg backdrop-blur flex flex-col justify-between">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-emerald-400">
                      Healthy Queries
                    </span>
                    <span className="flex h-2 w-2 rounded-full bg-emerald-400 shadow-sm shadow-emerald-500" />
                  </div>
                  <div className="mt-3">
                    <span className="font-mono text-3xl font-black text-white">
                      {data.findings_summary?.HEALTHY ??
                        Math.max(
                          0,
                          data.total_queries_analyzed -
                            ((data.findings_summary?.HIGH ?? 0) +
                              (data.findings_summary?.MEDIUM ?? 0) +
                              (data.findings_summary?.LOW ?? 0))
                        )}
                    </span>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Dispatched using efficient indexed lookups
                    </p>
                  </div>
                </div>
              </div>
            </div>

            {/* Findings Section */}
            <div className="space-y-5">
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <div className="flex items-center gap-2">
                  <Layers className="h-5 w-5 text-cyan-400" />
                  <h2 className="text-base font-bold tracking-tight text-white sm:text-lg">
                    Detected Findings & Remediation Plan
                  </h2>
                  <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-bold text-slate-300">
                    {data.findings.length}
                  </span>
                </div>
              </div>

              {data.findings.length === 0 ? (
                /* Empty state when no issues detected */
                <div className="rounded-2xl border border-emerald-900/40 bg-slate-900/60 p-8 text-center backdrop-blur">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl bg-emerald-500/10 text-emerald-400">
                    <ShieldCheck className="h-6 w-6" />
                  </div>
                  <h3 className="mt-4 text-base font-bold text-white">
                    Optimal Database Health
                  </h3>
                  <p className="mt-1.5 text-xs text-slate-400 max-w-md mx-auto">
                    No anti-patterns, missing indexes, or transaction hazards were detected in this analysis run.
                  </p>
                </div>
              ) : (
                /* List of findings */
                <div className="space-y-4">
                  {data.findings.map((finding) => (
                    <PublicFindingCard key={finding.id} finding={finding} />
                  ))}
                </div>
              )}
            </div>

            {/* Non-Intrusive Bottom Call-To-Action (Requirement 4) */}
            <div className="rounded-2xl border border-slate-800 bg-gradient-to-r from-slate-900/90 via-cyan-950/20 to-slate-900/90 p-6 shadow-xl backdrop-blur-xl">
              <div className="flex flex-col items-center justify-between gap-4 sm:flex-row">
                <div className="space-y-1 text-center sm:text-left">
                  <div className="flex items-center justify-center sm:justify-start gap-2 text-cyan-400">
                    <Sparkles className="h-4 w-4" />
                    <h3 className="text-sm font-bold text-white">
                      Want to see your full project history?
                    </h3>
                  </div>
                  <p className="text-xs text-slate-400">
                    Sign in to your dashboard to compare optimizations over time, inspect historical query latency, and configure team alerts.
                  </p>
                </div>
                <Link
                  href="/login"
                  className="inline-flex items-center gap-2 rounded-xl bg-cyan-500 px-4 py-2 text-xs font-bold text-slate-950 transition hover:bg-cyan-400 shrink-0"
                >
                  <span>Sign in to dashboard</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            {/* Read-Only Public Footer */}
            <footer className="pt-6 pb-12 text-center text-[11px] text-slate-500 border-t border-slate-900">
              <p>
                Autonomous Database Telemetry • Generated by db-analyzer • Read-Only View
              </p>
            </footer>
          </div>
        )}
      </main>
    </div>
  );
}
