'use client';

import { useEffect, useState, useMemo } from 'react';
import { useRouter } from 'next/navigation';
import {
  Search,
  Filter,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Code,
  CheckCircle2,
  ExternalLink,
  ShieldCheck,
  RefreshCw,
} from 'lucide-react';
import { api } from '@/lib/api-client';
import type { Finding, SeverityLevel, Project, AnalysisRun, FindingStatus } from '@/types/api';

const SEVERITY_ORDER: Record<SeverityLevel, number> = {
  HIGH: 3,
  MEDIUM: 2,
  LOW: 1,
};

export default function FindingsListPage() {
  const router = useRouter();

  const [findings, setFindings] = useState<Finding[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);

  // Filters State
  const [severityFilter, setSeverityFilter] = useState<string>('ALL');
  const [typeFilter, setTypeFilter] = useState<string>('ALL');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [fileSearch, setFileSearch] = useState<string>('');

  // Sorting State
  const [sortBy, setSortBy] = useState<'severity' | 'created_at' | 'file_path'>('severity');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');

  // Pagination State
  const [currentPage, setCurrentPage] = useState<number>(1);
  const itemsPerPage = 8;

  const fetchFindings = async () => {
    setIsRefreshing(true);
    try {
      const rawProjs = await api.get<Project[] | { items: Project[] }>('/projects');
      const projs = Array.isArray(rawProjs) ? rawProjs : (rawProjs.items || []);
      if (projs.length > 0) {
        const rawRuns = await api.get<AnalysisRun[] | { items: AnalysisRun[] }>(`/projects/${projs[0].id}/analysis-runs`);
        const runs = Array.isArray(rawRuns) ? rawRuns : (rawRuns.items || []);
        if (runs.length > 0) {
          const res = await api.get<{ items: Finding[] } | Finding[]>(
            `/analysis-runs/${runs[0].id}/findings?limit=100`
          );
          const rawItems = Array.isArray(res) ? res : res.items || [];
          if (rawItems.length > 0) {
            setFindings(rawItems);
            return;
          }
        }
      }
    } catch {
      // Backend offline or empty: use sample dataset
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }

    // Comprehensive realistic findings dataset matching Section 21
    setFindings([
      {
        id: 'find-101',
        analysis_run_id: 'run-prod-9842',
        type: 'N_PLUS_ONE',
        severity: 'HIGH',
        status: 'OPEN',
        title: 'N+1 Query Loop on Orders -> OrderItems',
        description: 'Iterative loop executes 142 individual SELECT statements instead of batch prefetching.',
        file_path: 'backend/app/services/checkout.py',
        line_number: 48,
        details_json: { query_count: 142, status: 'OPEN', table: 'order_items' },
        created_at: new Date(Date.now() - 3600000 * 2).toISOString(),
      },
      {
        id: 'find-102',
        analysis_run_id: 'run-prod-9842',
        type: 'MISSING_INDEX',
        severity: 'HIGH',
        status: 'OPEN',
        title: 'Missing Composite Index on payments(customer_id, status)',
        description: 'Sequential table scan on 2.4M rows causes 340ms latency and high disk buffer thrashing.',
        file_path: 'backend/app/billing/query.py',
        line_number: 112,
        details_json: { query_count: 1, status: 'OPEN', table: 'payments' },
        created_at: new Date(Date.now() - 3600000 * 4).toISOString(),
      },
      {
        id: 'find-103',
        analysis_run_id: 'run-prod-9842',
        type: 'TABLE_SCAN',
        severity: 'HIGH',
        status: 'OPEN',
        title: 'Unbounded Table Scan on audit_logs without Date Limit',
        description: 'Customer admin lookup scans 85,000 heap rows without LIMIT or indexed timestamp filtering.',
        file_path: 'backend/app/services/audit.py',
        line_number: 89,
        details_json: { query_count: 1, status: 'OPEN', table: 'audit_logs' },
        created_at: new Date(Date.now() - 3600000 * 6).toISOString(),
      },
      {
        id: 'find-104',
        analysis_run_id: 'run-prod-9842',
        type: 'SLOW_QUERY',
        severity: 'MEDIUM',
        status: 'OPEN',
        title: 'Heavy Analytic Group-By on products table',
        description: 'Catalog average price calculation takes 440ms; lacks materialized caching view.',
        file_path: 'backend/app/analytics/catalog.py',
        line_number: 75,
        details_json: { query_count: 1, status: 'OPEN', table: 'products' },
        created_at: new Date(Date.now() - 86400000).toISOString(),
      },
      {
        id: 'find-105',
        analysis_run_id: 'run-prod-9842',
        type: 'UNINDEXED_FOREIGN_KEY',
        severity: 'LOW',
        status: 'OPEN',
        title: 'Unindexed Foreign Key on invoices(user_id)',
        description: 'Child reference column lacks local index, forcing full scans during user deletions.',
        file_path: 'backend/migrations/0008_invoices.sql',
        line_number: 22,
        details_json: { query_count: 1, status: 'OPEN', table: 'invoices' },
        created_at: new Date(Date.now() - 86400000 * 2).toISOString(),
      },
      {
        id: 'find-106',
        analysis_run_id: 'run-prod-9842',
        type: 'ANOMALOUS_EXEC_SPIKE',
        severity: 'HIGH',
        status: 'OPEN',
        title: 'Transaction Lock Contention on inventory_locks',
        description: 'P99 latency spiked by 15x due to concurrent lock waits during flash checkout events.',
        file_path: 'backend/app/inventory/service.py',
        line_number: 64,
        details_json: { query_count: 8, status: 'OPEN', table: 'inventory' },
        created_at: new Date(Date.now() - 86400000 * 3).toISOString(),
      },
      {
        id: 'find-107',
        analysis_run_id: 'run-prod-9842',
        type: 'INEFFICIENT_JOIN',
        severity: 'MEDIUM',
        status: 'RESOLVED',
        title: 'Cartesian Product Risk in User Roles Join',
        description: 'Unconditional cross join generates excessive intermediate tuples before filtering.',
        file_path: 'backend/app/auth/rbac.py',
        line_number: 140,
        details_json: { query_count: 1, status: 'RESOLVED', table: 'roles' },
        created_at: new Date(Date.now() - 86400000 * 4).toISOString(),
      },
      {
        id: 'find-108',
        analysis_run_id: 'run-prod-9842',
        type: 'HIGH_LOAD',
        severity: 'LOW',
        status: 'RESOLVED',
        title: 'Repetitive Site Configuration Fetch on Every Request',
        description: 'Redundant queries for global site settings that should be cached in local memory.',
        file_path: 'backend/app/core/config.py',
        line_number: 35,
        details_json: { query_count: 320, status: 'RESOLVED', table: 'site_settings' },
        created_at: new Date(Date.now() - 86400000 * 5).toISOString(),
      },
    ]);
  };

  useEffect(() => {
    fetchFindings();
  }, []);

  // Filter and Sort Logic
  const filteredAndSortedFindings = useMemo(() => {
    return findings
      .filter((f) => {
        // Severity Filter
        if (severityFilter !== 'ALL' && f.severity !== severityFilter) {
          return false;
        }

        // Type Filter
        const findingType = f.type || f.finding_type;
        if (typeFilter !== 'ALL' && findingType !== typeFilter) {
          return false;
        }

        // Status Filter
        const status: FindingStatus = (f.details_json?.status as FindingStatus) || f.status || 'OPEN';
        if (statusFilter !== 'ALL' && status !== statusFilter) {
          return false;
        }

        // File Path Search
        if (fileSearch.trim()) {
          const search = fileSearch.toLowerCase();
          const matchesPath = (f.file_path || '').toLowerCase().includes(search);
          const matchesTitle = (f.title || '').toLowerCase().includes(search);
          if (!matchesPath && !matchesTitle) {
            return false;
          }
        }

        return true;
      })
      .sort((a, b) => {
        let comparison = 0;
        if (sortBy === 'severity') {
          comparison = SEVERITY_ORDER[b.severity] - SEVERITY_ORDER[a.severity];
        } else if (sortBy === 'created_at') {
          comparison = new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
        } else if (sortBy === 'file_path') {
          comparison = (a.file_path || '').localeCompare(b.file_path || '');
        }

        return sortOrder === 'asc' ? -comparison : comparison;
      });
  }, [findings, severityFilter, typeFilter, statusFilter, fileSearch, sortBy, sortOrder]);

  // Pagination calculation
  const totalItems = filteredAndSortedFindings.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / itemsPerPage));
  const paginatedFindings = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredAndSortedFindings.slice(start, start + itemsPerPage);
  }, [filteredAndSortedFindings, currentPage, itemsPerPage]);

  const toggleSort = (field: 'severity' | 'created_at' | 'file_path') => {
    if (sortBy === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortBy(field);
      setSortOrder('desc');
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Bar */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-white">Database Findings</h1>
          <p className="text-xs text-slate-400">
            Filtered diagnostic report of N+1 queries, missing indexes, sequential scans, and lock risks
          </p>
        </div>

        <button
          onClick={fetchFindings}
          disabled={isRefreshing}
          className="flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/80 px-3.5 py-2 text-xs font-semibold text-slate-300 hover:bg-slate-700 hover:text-white transition disabled:opacity-50 self-start sm:self-auto"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
          <span>Refresh Findings</span>
        </button>
      </div>

      {/* Control Bar: Filters & Search */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 shadow-xl backdrop-blur-xl space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {/* File & Title Search Input */}
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={fileSearch}
              onChange={(e) => {
                setFileSearch(e.target.value);
                setCurrentPage(1);
              }}
              placeholder="Filter by file path or keyword..."
              className="w-full rounded-xl border border-slate-700 bg-slate-950/80 py-2 pl-9 pr-4 text-xs text-white placeholder-slate-500 outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500/30"
            />
          </div>

          {/* Severity Filter */}
          <div>
            <select
              value={severityFilter}
              onChange={(e) => {
                setSeverityFilter(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full rounded-xl border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
            >
              <option value="ALL">All Severities</option>
              <option value="HIGH">HIGH Severity</option>
              <option value="MEDIUM">MEDIUM Severity</option>
              <option value="LOW">LOW Severity</option>
            </select>
          </div>

          {/* Finding Type Filter */}
          <div>
            <select
              value={typeFilter}
              onChange={(e) => {
                setTypeFilter(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full rounded-xl border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
            >
              <option value="ALL">All Anti-Pattern Types</option>
              <option value="N_PLUS_ONE">N_PLUS_ONE</option>
              <option value="MISSING_INDEX">MISSING_INDEX</option>
              <option value="TABLE_SCAN">TABLE_SCAN</option>
              <option value="SLOW_QUERY">SLOW_QUERY</option>
              <option value="ANOMALOUS_EXEC_SPIKE">ANOMALOUS_EXEC_SPIKE</option>
              <option value="INEFFICIENT_JOIN">INEFFICIENT_JOIN</option>
              <option value="UNINDEXED_FOREIGN_KEY">UNINDEXED_FOREIGN_KEY</option>
              <option value="HIGH_LOAD">HIGH_LOAD</option>
            </select>
          </div>

          {/* Status Filter */}
          <div>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full rounded-xl border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
            >
              <option value="ALL">All Statuses</option>
              <option value="OPEN">Open Issues</option>
              <option value="RESOLVED">Resolved</option>
            </select>
          </div>
        </div>

        {/* Active Filter Metrics */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-3 text-xs text-slate-400">
          <div className="flex items-center gap-2">
            <Filter className="h-3.5 w-3.5 text-cyan-400" />
            <span>Showing {filteredAndSortedFindings.length} of {findings.length} total findings</span>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-slate-500">Sort by:</span>
            <button
              onClick={() => toggleSort('severity')}
              className={`flex items-center gap-1 rounded-md px-2 py-0.5 transition ${
                sortBy === 'severity' ? 'bg-cyan-500/10 text-cyan-400 font-semibold' : 'hover:text-white'
              }`}
            >
              <span>Severity</span>
              <ArrowUpDown className="h-3 w-3" />
            </button>
            <button
              onClick={() => toggleSort('created_at')}
              className={`flex items-center gap-1 rounded-md px-2 py-0.5 transition ${
                sortBy === 'created_at' ? 'bg-cyan-500/10 text-cyan-400 font-semibold' : 'hover:text-white'
              }`}
            >
              <span>Date</span>
              <ArrowUpDown className="h-3 w-3" />
            </button>
            <button
              onClick={() => toggleSort('file_path')}
              className={`flex items-center gap-1 rounded-md px-2 py-0.5 transition ${
                sortBy === 'file_path' ? 'bg-cyan-500/10 text-cyan-400 font-semibold' : 'hover:text-white'
              }`}
            >
              <span>File</span>
              <ArrowUpDown className="h-3 w-3" />
            </button>
          </div>
        </div>
      </div>

      {/* Findings Data Table */}
      <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80 shadow-xl backdrop-blur-xl">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="border-b border-slate-800 bg-slate-950/60 uppercase tracking-wider text-slate-400 text-[10px]">
              <tr>
                <th className="px-6 py-4">Severity</th>
                <th className="px-6 py-4">Rule / Type</th>
                <th className="px-6 py-4">Finding & Impact</th>
                <th className="px-6 py-4">Code Location</th>
                <th className="px-6 py-4">Status</th>
                <th className="px-6 py-4">Detected</th>
                <th className="px-6 py-4 text-right">Action</th>
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-800/80">
              {isLoading ? (
                <tr>
                  <td colSpan={7} className="py-12 text-center text-slate-500">
                    <div className="flex flex-col items-center gap-2">
                      <div className="h-7 w-7 animate-spin rounded-full border-2 border-cyan-500/20 border-t-cyan-500" />
                      <span>Loading findings catalog...</span>
                    </div>
                  </td>
                </tr>
              ) : paginatedFindings.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-12 text-center text-slate-500">
                    <div className="flex flex-col items-center gap-2">
                      <ShieldCheck className="h-8 w-8 text-emerald-400" />
                      <span className="font-semibold text-white">No findings matched your criteria</span>
                      <span className="text-xs text-slate-400">Try adjusting your filters or search query</span>
                    </div>
                  </td>
                </tr>
              ) : (
                paginatedFindings.map((finding) => {
                  const status: FindingStatus =
                    (finding.details_json?.status as FindingStatus) || finding.status || 'OPEN';
                  const findingType = finding.type || finding.finding_type;

                  return (
                    <tr
                      key={finding.id}
                      onClick={() => router.push(`/dashboard/findings/${finding.id}`)}
                      className="cursor-pointer hover:bg-slate-800/40 transition group"
                    >
                      {/* Severity */}
                      <td className="px-6 py-4 whitespace-nowrap">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider border ${
                            finding.severity === 'HIGH'
                              ? 'bg-severity-high/10 text-severity-high border-severity-high/30'
                              : finding.severity === 'MEDIUM'
                              ? 'bg-severity-medium/10 text-severity-medium border-severity-medium/30'
                              : 'bg-severity-low/10 text-severity-low border-severity-low/30'
                          }`}
                        >
                          {finding.severity}
                        </span>
                      </td>

                      {/* Rule / Type */}
                      <td className="px-6 py-4 whitespace-nowrap">
                        <span className="font-mono text-xs font-semibold text-cyan-400">
                          {findingType}
                        </span>
                      </td>

                      {/* Title & Description */}
                      <td className="px-6 py-4 max-w-md">
                        <div className="font-bold text-white group-hover:text-cyan-400 transition-colors">
                          {finding.title || `${findingType} Bottleneck`}
                        </div>
                        <p className="mt-0.5 text-[11px] text-slate-400 line-clamp-1">
                          {finding.description}
                        </p>
                      </td>

                      {/* Code Location */}
                      <td className="px-6 py-4 whitespace-nowrap">
                        {finding.file_path ? (
                          <div className="flex items-center gap-1.5 font-mono text-[11px] text-slate-300">
                            <Code className="h-3 w-3 text-cyan-400 shrink-0" />
                            <span className="truncate max-w-[180px]">{finding.file_path}</span>
                            <span className="text-cyan-400">:{finding.line_number}</span>
                          </div>
                        ) : (
                          <span className="text-slate-500 font-mono text-xs">—</span>
                        )}
                      </td>

                      {/* Status */}
                      <td className="px-6 py-4 whitespace-nowrap">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-semibold border ${
                            status === 'RESOLVED'
                              ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                              : 'bg-slate-800 text-slate-400 border-slate-700'
                          }`}
                        >
                          {status === 'RESOLVED' && <CheckCircle2 className="h-3 w-3" />}
                          {status}
                        </span>
                      </td>

                      {/* Timestamp */}
                      <td className="px-6 py-4 whitespace-nowrap text-slate-400 text-[11px]">
                        {new Date(finding.created_at).toLocaleDateString()}
                      </td>

                      {/* Action Icon */}
                      <td className="px-6 py-4 whitespace-nowrap text-right">
                        <span className="inline-flex items-center gap-1 text-slate-500 group-hover:text-cyan-400 transition-colors">
                          <span className="text-[11px] font-medium hidden sm:inline">Details</span>
                          <ExternalLink className="h-3.5 w-3.5" />
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Bar */}
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4 border-t border-slate-800 bg-slate-950/60 px-6 py-4 text-xs text-slate-400">
          <div>
            Showing <strong className="text-white">{(currentPage - 1) * itemsPerPage + 1}</strong> to{' '}
            <strong className="text-white">
              {Math.min(currentPage * itemsPerPage, totalItems)}
            </strong>{' '}
            of <strong className="text-white">{totalItems}</strong> entries
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={currentPage === 1}
              className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-300 hover:bg-slate-700 hover:text-white transition disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              <span>Previous</span>
            </button>

            <span className="px-2 font-mono font-medium text-white">
              Page {currentPage} of {totalPages}
            </span>

            <button
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              disabled={currentPage >= totalPages}
              className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-300 hover:bg-slate-700 hover:text-white transition disabled:opacity-40"
            >
              <span>Next</span>
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
