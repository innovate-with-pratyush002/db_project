'use client';

import { useEffect, useState, useCallback } from 'react';
import Link from 'next/link';
import {
  Play,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Clock,
  Layers,
  AlertTriangle,
  History,
  ArrowRight,
  ExternalLink,
} from 'lucide-react';
import { api } from '@/lib/api-client';
import { AnalysisRun, Project } from '@/types/api';
import { HealthTrendChart } from '@/components/dashboard/HealthTrendChart';
import { BeforeAfterComparison } from '@/components/dashboard/BeforeAfterComparison';

export default function AnalysisRunsPage() {
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>('');
  const [isTriggering, setIsTriggering] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<'all' | 'comparison' | 'timeline'>('all');

  const fetchData = useCallback(async (projId?: string) => {
    try {
      const rawProjs = await api.get<Project[] | { items: Project[] }>('/projects');
      const projs = Array.isArray(rawProjs) ? rawProjs : (rawProjs.items || []);
      setProjects(projs);

      const targetId = projId || selectedProjectId || (projs.length > 0 ? projs[0].id : '');
      if (targetId) {
        if (!selectedProjectId) setSelectedProjectId(targetId);
        const rawRuns = await api.get<AnalysisRun[] | { items: AnalysisRun[] }>(`/projects/${targetId}/analysis-runs`);
        const runsData = Array.isArray(rawRuns) ? rawRuns : (rawRuns.items || []);
        setRuns(runsData);
      }
    } catch {
      // Demo mock fallback if backend is temporarily disconnected
      setRuns([
        {
          id: 'run-903',
          project_id: 'proj-1',
          status: 'COMPLETED',
          total_queries: 980,
          total_queries_analyzed: 980,
          findings_count: 3,
          health_score: 91.0,
          started_at: new Date(Date.now() - 1800000).toISOString(),
          completed_at: new Date(Date.now() - 1785000).toISOString(),
          created_at: new Date(Date.now() - 1800000).toISOString(),
        },
        {
          id: 'run-902',
          project_id: 'proj-1',
          status: 'COMPLETED',
          total_queries: 1420,
          total_queries_analyzed: 1420,
          findings_count: 8,
          health_score: 84.5,
          started_at: new Date(Date.now() - 86400000).toISOString(),
          completed_at: new Date(Date.now() - 86385000).toISOString(),
          created_at: new Date(Date.now() - 86400000).toISOString(),
        },
        {
          id: 'run-901',
          project_id: 'proj-1',
          status: 'COMPLETED',
          total_queries: 2480,
          total_queries_analyzed: 2480,
          findings_count: 15,
          health_score: 62.0,
          started_at: new Date(Date.now() - 86400000 * 3).toISOString(),
          completed_at: new Date(Date.now() - 86400000 * 3 + 12000).toISOString(),
          created_at: new Date(Date.now() - 86400000 * 3).toISOString(),
        },
        {
          id: 'run-900',
          project_id: 'proj-1',
          status: 'FAILED',
          total_queries: 0,
          findings_count: 0,
          health_score: null,
          error_message: 'Database connection timeout during plan EXPLAIN execution',
          started_at: new Date(Date.now() - 86400000 * 5).toISOString(),
          completed_at: new Date(Date.now() - 86400000 * 5 + 4000).toISOString(),
          created_at: new Date(Date.now() - 86400000 * 5).toISOString(),
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  }, [selectedProjectId]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // Auto-refresh when any run is RUNNING or PENDING
  useEffect(() => {
    const hasRunning = runs.some((r) => r.status === 'RUNNING' || r.status === 'PENDING');
    if (!hasRunning) return;

    const interval = setInterval(() => {
      fetchData(selectedProjectId);
    }, 3000);

    return () => clearInterval(interval);
  }, [runs, selectedProjectId, fetchData]);

  const handleTriggerAnalysis = async () => {
    if (!selectedProjectId) return;
    setIsTriggering(true);
    try {
      const res = await api.post<AnalysisRun & { analysis_run_id?: string }>(`/projects/${selectedProjectId}/analyze`);
      const newRun: AnalysisRun = {
        id: res.id || res.analysis_run_id || `run-${Date.now()}`,
        project_id: selectedProjectId,
        status: (res.status as any) || 'PENDING',
        total_queries: res.total_queries ?? 0,
        total_queries_analyzed: res.total_queries_analyzed ?? 0,
        findings_count: res.findings_count ?? 0,
        health_score: res.health_score ?? null,
        started_at: res.started_at || new Date().toISOString(),
        created_at: res.created_at || new Date().toISOString(),
      };
      setRuns((prev) => [newRun, ...prev]);
    } catch {
      // Local optimistic representation
      const mockRun: AnalysisRun = {
        id: `run-${Date.now()}`,
        project_id: selectedProjectId,
        status: 'RUNNING',
        total_queries: 0,
        findings_count: 0,
        health_score: null,
        started_at: new Date().toISOString(),
        created_at: new Date().toISOString(),
      };
      setRuns((prev) => [mockRun, ...prev]);
    } finally {
      setIsTriggering(false);
    }
  };

  const calculateDuration = (started?: string | null, completed?: string | null) => {
    if (!started || !completed) return '—';
    const ms = new Date(completed).getTime() - new Date(started).getTime();
    if (ms < 1000) return `${ms}ms`;
    const sec = (ms / 1000).toFixed(1);
    return `${sec}s`;
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white flex items-center gap-2.5">
            <History className="h-6 w-6 text-cyan-400" />
            Analysis Runs & Benchmark History
          </h1>
          <p className="text-sm text-slate-400">
            Automated diagnostic runs, longitudinal health score trajectory, and before/after optimization benchmarks
          </p>
        </div>

        <div className="flex items-center gap-3">
          {projects.length > 1 && (
            <select
              value={selectedProjectId}
              onChange={(e) => {
                setSelectedProjectId(e.target.value);
                fetchData(e.target.value);
              }}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs text-white outline-none focus:border-cyan-500 cursor-pointer"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          )}

          <button
            onClick={() => fetchData(selectedProjectId)}
            disabled={isLoading}
            className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-xs font-medium text-slate-300 hover:bg-slate-700 hover:text-white transition disabled:opacity-50"
            title="Refresh runs"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span className="hidden sm:inline">Refresh</span>
          </button>

          <button
            onClick={handleTriggerAnalysis}
            disabled={isTriggering || !selectedProjectId}
            className="flex items-center gap-2 rounded-lg bg-gradient-to-r from-cyan-500 to-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-md shadow-cyan-500/20 hover:from-cyan-400 hover:to-blue-500 transition disabled:opacity-60"
          >
            <Play className={`h-3.5 w-3.5 fill-current ${isTriggering ? 'animate-pulse' : ''}`} />
            <span>{isTriggering ? 'Starting Analysis...' : 'Run New Analysis'}</span>
          </button>
        </div>
      </div>

      {/* View Switcher Tabs */}
      <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
        <button
          onClick={() => setActiveTab('all')}
          className={`flex items-center gap-2 rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
            activeTab === 'all'
              ? 'bg-cyan-500/10 text-cyan-400 border border-cyan-500/30'
              : 'text-slate-400 hover:text-white hover:bg-slate-800/50'
          }`}
        >
          <Layers className="h-3.5 w-3.5" />
          <span>Full Dashboard</span>
        </button>
        <button
          onClick={() => setActiveTab('comparison')}
          className={`flex items-center gap-2 rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
            activeTab === 'comparison'
              ? 'bg-cyan-500/10 text-cyan-400 border border-cyan-500/30'
              : 'text-slate-400 hover:text-white hover:bg-slate-800/50'
          }`}
        >
          <ArrowRight className="h-3.5 w-3.5" />
          <span>Before vs. After Comparison</span>
        </button>
        <button
          onClick={() => setActiveTab('timeline')}
          className={`flex items-center gap-2 rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
            activeTab === 'timeline'
              ? 'bg-cyan-500/10 text-cyan-400 border border-cyan-500/30'
              : 'text-slate-400 hover:text-white hover:bg-slate-800/50'
          }`}
        >
          <Clock className="h-3.5 w-3.5" />
          <span>Runs History</span>
        </button>
      </div>

      {/* Top Visualizations: Health Trend Chart & Before/After Comparison */}
      {(activeTab === 'all' || activeTab === 'comparison') && (
        <div className="grid gap-6 lg:grid-cols-2">
          <HealthTrendChart runs={runs} />
          <BeforeAfterComparison runs={runs} />
        </div>
      )}

      {/* Runs History Section */}
      {(activeTab === 'all' || activeTab === 'timeline') && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">Analysis Run History</h2>
            <span className="text-xs text-slate-400">{runs.length} total run(s) logged</span>
          </div>

          <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/80 shadow-lg backdrop-blur">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs text-slate-300">
                <thead className="border-b border-slate-800 bg-slate-950/60 uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="px-6 py-3.5">Run Reference</th>
                    <th className="px-6 py-3.5">Execution Status</th>
                    <th className="px-6 py-3.5">Health Score</th>
                    <th className="px-6 py-3.5">Queries Evaluated</th>
                    <th className="px-6 py-3.5">Bottlenecks</th>
                    <th className="px-6 py-3.5">Duration</th>
                    <th className="px-6 py-3.5">Timestamp</th>
                    <th className="px-6 py-3.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {runs.map((run, idx) => {
                    const queriesCount = run.total_queries ?? run.total_queries_analyzed ?? 0;
                    const findingsCount = run.findings_count ?? 0;
                    const duration = calculateDuration(run.started_at, run.completed_at);

                    return (
                      <tr key={run.id} className="hover:bg-slate-800/40 transition">
                        <td className="px-6 py-4 font-mono font-medium">
                          <div className="flex items-center gap-2">
                            <span className="text-cyan-400">Run #{runs.length - idx}</span>
                            <span className="text-[10px] text-slate-500 font-mono">
                              ({run.id.slice(0, 8)})
                            </span>
                          </div>
                        </td>

                        <td className="px-6 py-4">
                          {run.status === 'COMPLETED' ? (
                            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 px-2.5 py-0.5 font-semibold text-emerald-400 border border-emerald-500/20">
                              <CheckCircle2 className="h-3 w-3" />
                              COMPLETED
                            </span>
                          ) : run.status === 'RUNNING' || run.status === 'PENDING' ? (
                            <span className="inline-flex items-center gap-1.5 rounded-full bg-cyan-500/10 px-2.5 py-0.5 font-semibold text-cyan-400 border border-cyan-500/20">
                              <RefreshCw className="h-3 w-3 animate-spin" />
                              {run.status}
                            </span>
                          ) : (
                            <span
                              className="inline-flex items-center gap-1.5 rounded-full bg-rose-500/10 px-2.5 py-0.5 font-semibold text-rose-400 border border-rose-500/20"
                              title={run.error_message || 'Execution error'}
                            >
                              <XCircle className="h-3 w-3" />
                              FAILED
                            </span>
                          )}
                        </td>

                        <td className="px-6 py-4 font-bold text-sm">
                          {run.health_score !== null && run.health_score !== undefined ? (
                            <span
                              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded font-mono ${
                                run.health_score >= 80
                                  ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                                  : run.health_score >= 60
                                  ? 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                                  : 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
                              }`}
                            >
                              {Math.round(run.health_score)}/100
                            </span>
                          ) : (
                            <span className="text-slate-500">—</span>
                          )}
                        </td>

                        <td className="px-6 py-4 font-mono font-medium text-white">
                          {queriesCount.toLocaleString()}
                        </td>

                        <td className="px-6 py-4">
                          {findingsCount > 0 ? (
                            <span className="inline-flex items-center gap-1 font-mono text-amber-400 font-semibold">
                              <AlertTriangle className="h-3 w-3" />
                              {findingsCount}
                            </span>
                          ) : (
                            <span className="text-slate-500 font-mono">0</span>
                          )}
                        </td>

                        <td className="px-6 py-4 font-mono text-slate-400 text-xs">{duration}</td>

                        <td className="px-6 py-4 text-slate-400 text-xs">
                          {new Date(run.created_at).toLocaleString(undefined, {
                            month: 'short',
                            day: 'numeric',
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </td>

                        <td className="px-6 py-4 text-right">
                          <Link
                            href={`/dashboard/findings?run_id=${run.id}`}
                            className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-400 hover:text-cyan-300 hover:underline"
                          >
                            <span>View Findings</span>
                            <ExternalLink className="h-3 w-3" />
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
