'use client';

import { useEffect, useState, useMemo } from 'react';
import Link from 'next/link';
import {
  Search,
  ArrowUpDown,
  Clock,
  Zap,
  Terminal,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  X,
  ExternalLink,
  ShieldAlert,
  Code,
  Activity,
} from 'lucide-react';
import { api } from '@/lib/api-client';
import { CodeBlock } from '@/components/CodeBlock';
import type { QueryItem, Finding, Project, PaginatedResponse } from '@/types/api';

export default function QueriesPage() {
  const [queries, setQueries] = useState<QueryItem[]>([]);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [searchFilter, setSearchFilter] = useState('');
  const [sortBy, setSortBy] = useState<'execution_count' | 'avg_time' | 'total_time'>('execution_count');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [selectedQuery, setSelectedQuery] = useState<QueryItem | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);

  // Pagination
  const [currentPage, setCurrentPage] = useState<number>(1);
  const itemsPerPage = 8;

  const fetchData = async () => {
    setIsRefreshing(true);
    try {
      const rawProjs = await api.get<Project[] | { items: Project[] }>('/projects');
      const projs = Array.isArray(rawProjs) ? rawProjs : (rawProjs.items || []);
      if (projs.length > 0) {
        const [qRes, fRes] = await Promise.all([
          api.get<PaginatedResponse<QueryItem>>(`/projects/${projs[0].id}/queries?limit=100`),
          api.get<PaginatedResponse<Finding>>(`/analysis-runs/${projs[0].id}/findings?limit=100`).catch(() => ({ items: [] })),
        ]);

        if (qRes.items && qRes.items.length > 0) {
          setQueries(qRes.items);
        }
        if (fRes.items) {
          setFindings(fRes.items);
        }
        return;
      }
    } catch {
      // Demo dataset
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }

    // Realistic sample normalized queries matching PostgreSQL telemetry
    setQueries([
      {
        id: 'q-101',
        project_id: 'proj-1',
        query_hash: '9a4c81b21d',
        normalized_pattern: 'SELECT id, amount, status FROM payments WHERE customer_id = $1 AND status = $2 ORDER BY created_at DESC',
        raw_example: 'SELECT id, amount, status FROM payments WHERE customer_id = 9482 AND status = "PAID" ORDER BY created_at DESC',
        execution_count: 5120,
        total_execution_time_ms: 1740800,
        avg_execution_time_ms: 340.0,
        min_execution_time_ms: 22.0,
        max_execution_time_ms: 1820.0,
        rows_affected: 5120,
        created_at: new Date(Date.now() - 3600000 * 2).toISOString(),
        last_seen: new Date().toISOString(),
      },
      {
        id: 'q-102',
        project_id: 'proj-1',
        query_hash: '3f7a912e8b',
        normalized_pattern: 'SELECT id, order_id, product_id, quantity, unit_price FROM order_items WHERE order_id = $1',
        raw_example: 'SELECT id, order_id, product_id, quantity, unit_price FROM order_items WHERE order_id = 421',
        execution_count: 38400,
        total_execution_time_ms: 184320,
        avg_execution_time_ms: 4.8,
        min_execution_time_ms: 0.8,
        max_execution_time_ms: 48.5,
        rows_affected: 153600,
        created_at: new Date(Date.now() - 86400000).toISOString(),
        last_seen: new Date().toISOString(),
      },
      {
        id: 'q-103',
        project_id: 'proj-1',
        query_hash: 'b18d2f5e3c',
        normalized_pattern: 'SELECT category, count(*), avg(price), sum(inventory_count) FROM products GROUP BY category ORDER BY avg(price) DESC',
        raw_example: 'SELECT category, count(*), avg(price), sum(inventory_count) FROM products GROUP BY category ORDER BY avg(price) DESC',
        execution_count: 820,
        total_execution_time_ms: 360800,
        avg_execution_time_ms: 440.0,
        min_execution_time_ms: 180.0,
        max_execution_time_ms: 1420.0,
        rows_affected: 64,
        created_at: new Date(Date.now() - 86400000 * 2).toISOString(),
        last_seen: new Date().toISOString(),
      },
      {
        id: 'q-104',
        project_id: 'proj-1',
        query_hash: 'e2910fa841',
        normalized_pattern: 'SELECT * FROM audit_logs WHERE action = $1 ORDER BY created_at DESC',
        raw_example: 'SELECT * FROM audit_logs WHERE action = "USER_LOGIN" ORDER BY created_at DESC',
        execution_count: 1240,
        total_execution_time_ms: 272800,
        avg_execution_time_ms: 220.0,
        min_execution_time_ms: 40.0,
        max_execution_time_ms: 980.0,
        rows_affected: 85000,
        created_at: new Date(Date.now() - 86400000 * 3).toISOString(),
        last_seen: new Date().toISOString(),
      },
      {
        id: 'q-105',
        project_id: 'proj-1',
        query_hash: 'c40219db12',
        normalized_pattern: 'SELECT id, email, is_active FROM users WHERE email = $1',
        raw_example: 'SELECT id, email, is_active FROM users WHERE email = "admin@example.com"',
        execution_count: 42100,
        total_execution_time_ms: 37890,
        avg_execution_time_ms: 0.9,
        min_execution_time_ms: 0.3,
        max_execution_time_ms: 8.4,
        rows_affected: 42100,
        created_at: new Date(Date.now() - 86400000 * 4).toISOString(),
        last_seen: new Date().toISOString(),
      },
      {
        id: 'q-106',
        project_id: 'proj-1',
        query_hash: '77a83bc019',
        normalized_pattern: 'SELECT * FROM inventory WHERE product_id = $1 FOR UPDATE',
        raw_example: 'SELECT * FROM inventory WHERE product_id = 1042 FOR UPDATE',
        execution_count: 2450,
        total_execution_time_ms: 1249500,
        avg_execution_time_ms: 510.0,
        min_execution_time_ms: 1.2,
        max_execution_time_ms: 3820.0,
        rows_affected: 2450,
        created_at: new Date(Date.now() - 86400000 * 5).toISOString(),
        last_seen: new Date().toISOString(),
      },
      {
        id: 'q-107',
        project_id: 'proj-1',
        query_hash: '8fa1947b01',
        normalized_pattern: 'SELECT u.id, r.role, p.perm FROM users u JOIN roles r ON true JOIN permissions p ON p.role_id = r.id',
        raw_example: 'SELECT u.id, r.role, p.perm FROM users u JOIN roles r ON true JOIN permissions p ON p.role_id = r.id',
        execution_count: 310,
        total_execution_time_ms: 434000,
        avg_execution_time_ms: 1400.0,
        min_execution_time_ms: 600.0,
        max_execution_time_ms: 4500.0,
        rows_affected: 12000,
        created_at: new Date(Date.now() - 86400000 * 6).toISOString(),
        last_seen: new Date().toISOString(),
      },
    ]);

    setFindings([
      {
        id: 'find-101',
        analysis_run_id: 'run-prod-9842',
        type: 'N_PLUS_ONE',
        severity: 'HIGH',
        title: 'N+1 Query Loop on Orders -> OrderItems',
        description: 'Iterative loop executes 142 individual SELECT statements.',
        file_path: 'backend/app/services/checkout.py',
        line_number: 48,
        details_json: { table: 'order_items', child_pattern: 'SELECT id, order_id, product_id, quantity, unit_price FROM order_items WHERE order_id = $1' },
        created_at: new Date().toISOString(),
      },
      {
        id: 'find-102',
        analysis_run_id: 'run-prod-9842',
        type: 'MISSING_INDEX',
        severity: 'HIGH',
        title: 'Sequential Scan Bottleneck on payments(customer_id, status)',
        description: 'Missing composite index leads to 340ms average lookup time.',
        file_path: 'backend/app/billing/query.py',
        line_number: 112,
        details_json: { table: 'payments', parent_pattern: 'SELECT id, amount, status FROM payments WHERE customer_id = $1 AND status = $2 ORDER BY created_at DESC' },
        created_at: new Date().toISOString(),
      },
      {
        id: 'find-103',
        analysis_run_id: 'run-prod-9842',
        type: 'TABLE_SCAN',
        severity: 'HIGH',
        title: 'Unbounded Table Scan on audit_logs without Date Limit',
        description: '85,000 rows fetched without indexed filter.',
        file_path: 'backend/app/services/audit.py',
        line_number: 89,
        details_json: { table: 'audit_logs' },
        created_at: new Date().toISOString(),
      },
      {
        id: 'find-104',
        analysis_run_id: 'run-prod-9842',
        type: 'SLOW_QUERY',
        severity: 'MEDIUM',
        title: 'Heavy Analytic Group-By on products table',
        description: 'Catalog average price calculation takes 440ms; lacks materialized caching.',
        file_path: 'backend/app/analytics/catalog.py',
        line_number: 75,
        details_json: { table: 'products' },
        created_at: new Date().toISOString(),
      },
      {
        id: 'find-106',
        analysis_run_id: 'run-prod-9842',
        type: 'ANOMALOUS_EXEC_SPIKE',
        severity: 'HIGH',
        title: 'Row Lock Contention on inventory_locks',
        description: 'Lock-wait time spikes during concurrent checkouts.',
        file_path: 'backend/app/inventory/service.py',
        line_number: 64,
        details_json: { table: 'inventory' },
        created_at: new Date().toISOString(),
      },
    ]);
  };

  useEffect(() => {
    fetchData();
  }, []);

  // Filter & Sort Queries
  const filteredQueries = useMemo(() => {
    return queries
      .filter((q) => {
        const pattern = q.normalized_pattern || q.normalized_sql || '';
        const hash = q.query_hash || '';
        const search = searchFilter.toLowerCase();
        return pattern.toLowerCase().includes(search) || hash.toLowerCase().includes(search);
      })
      .sort((a, b) => {
        let aVal = 0;
        let bVal = 0;
        if (sortBy === 'execution_count') {
          aVal = a.execution_count ?? a.calls_count ?? 0;
          bVal = b.execution_count ?? b.calls_count ?? 0;
        } else if (sortBy === 'avg_time') {
          aVal = a.avg_execution_time_ms ?? a.mean_exec_time_ms ?? 0;
          bVal = b.avg_execution_time_ms ?? b.mean_exec_time_ms ?? 0;
        } else if (sortBy === 'total_time') {
          aVal = a.total_execution_time_ms ?? a.total_exec_time_ms ?? 0;
          bVal = b.total_execution_time_ms ?? b.total_exec_time_ms ?? 0;
        }

        return sortOrder === 'asc' ? aVal - bVal : bVal - aVal;
      });
  }, [queries, searchFilter, sortBy, sortOrder]);

  // Pagination slice
  const totalItems = filteredQueries.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / itemsPerPage));
  const paginatedQueries = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredQueries.slice(start, start + itemsPerPage);
  }, [filteredQueries, currentPage, itemsPerPage]);

  const toggleSort = (field: 'execution_count' | 'avg_time' | 'total_time') => {
    if (sortBy === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortBy(field);
      setSortOrder('desc');
    }
  };

  // Find findings related to the currently selected query
  const relatedFindings = useMemo(() => {
    if (!selectedQuery) return [];
    const pattern = (selectedQuery.normalized_pattern || selectedQuery.normalized_sql || '').toLowerCase();

    return findings.filter((f) => {
      const fTable = (f.details_json?.table as string | undefined)?.toLowerCase();
      const fPattern = (f.details_json?.parent_pattern as string | undefined)?.toLowerCase();
      const fChild = (f.details_json?.child_pattern as string | undefined)?.toLowerCase();

      if (fTable && pattern.includes(fTable)) return true;
      if (fPattern && (pattern.includes(fPattern) || fPattern.includes(pattern))) return true;
      if (fChild && (pattern.includes(fChild) || fChild.includes(pattern))) return true;
      return false;
    });
  }, [selectedQuery, findings]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-white">Normalized Query Patterns</h1>
          <p className="text-xs text-slate-400">
            Execution frequency, latency distribution, and linked architectural findings
          </p>
        </div>

        <button
          onClick={fetchData}
          disabled={isRefreshing}
          className="flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/80 px-3.5 py-2 text-xs font-semibold text-slate-300 hover:bg-slate-700 hover:text-white transition disabled:opacity-50 self-start sm:self-auto"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
          <span>Refresh Telemetry</span>
        </button>
      </div>

      {/* Control Bar: Search & Sort Buttons */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/80 p-4 shadow-xl backdrop-blur-xl">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={searchFilter}
            onChange={(e) => {
              setSearchFilter(e.target.value);
              setCurrentPage(1);
            }}
            placeholder="Search SQL query text, table name, or hash..."
            className="w-full rounded-xl border border-slate-700 bg-slate-950/80 py-2 pl-9 pr-4 text-xs text-white placeholder-slate-500 outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500/30"
          />
        </div>

        {/* Sort Controls */}
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-400">
          <span className="text-slate-500 mr-1">Sort by:</span>
          <button
            onClick={() => toggleSort('execution_count')}
            className={`flex items-center gap-1 rounded-lg px-2.5 py-1.5 transition ${
              sortBy === 'execution_count' ? 'bg-cyan-500/10 text-cyan-400 font-bold border border-cyan-500/20' : 'hover:text-white'
            }`}
          >
            <span>Executions</span>
            <ArrowUpDown className="h-3 w-3" />
          </button>
          <button
            onClick={() => toggleSort('avg_time')}
            className={`flex items-center gap-1 rounded-lg px-2.5 py-1.5 transition ${
              sortBy === 'avg_time' ? 'bg-cyan-500/10 text-cyan-400 font-bold border border-cyan-500/20' : 'hover:text-white'
            }`}
          >
            <span>Avg Latency</span>
            <ArrowUpDown className="h-3 w-3" />
          </button>
          <button
            onClick={() => toggleSort('total_time')}
            className={`flex items-center gap-1 rounded-lg px-2.5 py-1.5 transition ${
              sortBy === 'total_time' ? 'bg-cyan-500/10 text-cyan-400 font-bold border border-cyan-500/20' : 'hover:text-white'
            }`}
          >
            <span>Total Time</span>
            <ArrowUpDown className="h-3 w-3" />
          </button>
        </div>
      </div>

      {/* Queries Table */}
      <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80 shadow-xl backdrop-blur-xl">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="border-b border-slate-800 bg-slate-950/60 uppercase tracking-wider text-slate-400 text-[10px]">
              <tr>
                <th className="px-6 py-4">Query Pattern</th>
                <th className="px-6 py-4">Executions</th>
                <th className="px-6 py-4">Avg Latency</th>
                <th className="px-6 py-4">Total Time</th>
                <th className="px-6 py-4">Status</th>
                <th className="px-6 py-4 text-right">Inspect</th>
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-800/80">
              {isLoading ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-slate-500">
                    <div className="flex flex-col items-center gap-2">
                      <div className="h-7 w-7 animate-spin rounded-full border-2 border-cyan-500/20 border-t-cyan-500" />
                      <span>Loading query catalog...</span>
                    </div>
                  </td>
                </tr>
              ) : paginatedQueries.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-slate-500">
                    <Terminal className="h-8 w-8 mx-auto text-slate-600 mb-2" />
                    <span>No queries matched your search criteria</span>
                  </td>
                </tr>
              ) : (
                paginatedQueries.map((query) => {
                  const sql = query.normalized_pattern || query.normalized_sql || '';
                  const execCount = query.execution_count ?? query.calls_count ?? 0;
                  const avgMs = query.avg_execution_time_ms ?? query.mean_exec_time_ms ?? 0;
                  const totalMs = query.total_execution_time_ms ?? query.total_exec_time_ms ?? 0;

                  const isSlow = avgMs > 100;
                  const isMedium = avgMs >= 10 && avgMs <= 100;

                  return (
                    <tr
                      key={query.id}
                      onClick={() => setSelectedQuery(query)}
                      className={`cursor-pointer transition hover:bg-slate-800/40 group ${
                        selectedQuery?.id === query.id ? 'bg-cyan-500/5' : ''
                      }`}
                    >
                      {/* Query Pattern */}
                      <td className="px-6 py-4 max-w-md">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[10px] font-semibold text-cyan-400 bg-cyan-500/10 px-2 py-0.5 rounded border border-cyan-500/20">
                            {query.query_hash ? `HASH: ${query.query_hash}` : 'SQL'}
                          </span>
                        </div>
                        <p className="mt-1 font-mono text-[11px] text-slate-200 line-clamp-2 leading-relaxed">
                          {sql}
                        </p>
                      </td>

                      {/* Executions */}
                      <td className="px-6 py-4 whitespace-nowrap font-mono font-bold text-white">
                        {execCount.toLocaleString()}
                      </td>

                      {/* Avg Latency */}
                      <td className="px-6 py-4 whitespace-nowrap">
                        <div className="flex items-center gap-1.5">
                          <Clock className="h-3 w-3 text-slate-500" />
                          <span
                            className={`font-mono font-bold ${
                              isSlow
                                ? 'text-severity-high'
                                : isMedium
                                ? 'text-severity-medium'
                                : 'text-severity-healthy'
                            }`}
                          >
                            {avgMs.toFixed(1)} ms
                          </span>
                        </div>
                      </td>

                      {/* Total Time */}
                      <td className="px-6 py-4 whitespace-nowrap font-mono text-slate-300">
                        <div className="flex items-center gap-1.5">
                          <Zap className="h-3 w-3 text-slate-500" />
                          <span>{(totalMs / 1000).toFixed(1)} s</span>
                        </div>
                      </td>

                      {/* Latency Status Tier Badge */}
                      <td className="px-6 py-4 whitespace-nowrap">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider border ${
                            isSlow
                              ? 'bg-severity-high/10 text-severity-high border-severity-high/20'
                              : isMedium
                              ? 'bg-severity-medium/10 text-severity-medium border-severity-medium/20'
                              : 'bg-severity-healthy/10 text-severity-healthy border-severity-healthy/20'
                          }`}
                        >
                          {isSlow ? 'Slow' : isMedium ? 'Moderate' : 'Optimal'}
                        </span>
                      </td>

                      {/* Action */}
                      <td className="px-6 py-4 whitespace-nowrap text-right">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedQuery(query);
                          }}
                          className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-300 hover:border-cyan-500 hover:text-white transition"
                        >
                          Inspect Findings
                        </button>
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

      {/* Slide-over Inspector Drawer for Related Findings */}
      {selectedQuery && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm">
          <div className="flex h-full w-full max-w-xl flex-col border-l border-slate-800 bg-slate-900 shadow-2xl overflow-y-auto">
            {/* Drawer Header */}
            <div className="flex items-center justify-between border-b border-slate-800 p-6 bg-slate-950/60">
              <div className="flex items-center gap-2">
                <Terminal className="h-5 w-5 text-cyan-400" />
                <h2 className="text-base font-bold text-white">Query Details & Related Findings</h2>
              </div>
              <button
                onClick={() => setSelectedQuery(null)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                aria-label="Close drawer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="p-6 space-y-6 flex-1">
              {/* Query Metrics Summary Card */}
              <div className="grid grid-cols-3 gap-3 text-center">
                <div className="rounded-xl bg-slate-950/80 p-3 border border-slate-800">
                  <span className="text-[10px] uppercase text-slate-400">Total Calls</span>
                  <p className="font-mono text-base font-bold text-white mt-1">
                    {(selectedQuery.execution_count ?? selectedQuery.calls_count ?? 0).toLocaleString()}
                  </p>
                </div>
                <div className="rounded-xl bg-slate-950/80 p-3 border border-slate-800">
                  <span className="text-[10px] uppercase text-slate-400">Avg Latency</span>
                  <p className="font-mono text-base font-bold text-cyan-400 mt-1">
                    {(selectedQuery.avg_execution_time_ms ?? selectedQuery.mean_exec_time_ms ?? 0).toFixed(1)} ms
                  </p>
                </div>
                <div className="rounded-xl bg-slate-950/80 p-3 border border-slate-800">
                  <span className="text-[10px] uppercase text-slate-400">Total Duration</span>
                  <p className="font-mono text-base font-bold text-white mt-1">
                    {((selectedQuery.total_execution_time_ms ?? selectedQuery.total_exec_time_ms ?? 0) / 1000).toFixed(1)} s
                  </p>
                </div>
              </div>

              {/* Syntax Highlighted SQL Pattern */}
              <div>
                <span className="text-xs font-bold uppercase tracking-wider text-slate-400 block mb-2">
                  Normalized SQL Pattern
                </span>
                <CodeBlock
                  code={selectedQuery.normalized_pattern || selectedQuery.normalized_sql || ''}
                  language="sql"
                  title="Normalized SQL Template"
                  showLineNumbers={false}
                />
              </div>

              {/* Related Findings Section */}
              <div className="space-y-3">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                  <div className="flex items-center gap-2">
                    <Activity className="h-4 w-4 text-yellow-400" />
                    <h3 className="text-sm font-bold text-white">
                      Linked Diagnostic Findings ({relatedFindings.length})
                    </h3>
                  </div>
                </div>

                {relatedFindings.length === 0 ? (
                  <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-6 text-center text-xs text-slate-400">
                    <ShieldAlert className="h-6 w-6 mx-auto text-emerald-400 mb-1.5" />
                    <p className="font-semibold text-white">No active anti-pattern findings</p>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      This query execution plan conforms to standard index and fetch thresholds.
                    </p>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {relatedFindings.map((finding) => (
                      <div
                        key={finding.id}
                        className="rounded-xl border border-slate-800 bg-slate-950/80 p-4 space-y-2 hover:border-slate-700 transition"
                      >
                        <div className="flex items-center justify-between">
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase border ${
                              finding.severity === 'HIGH'
                                ? 'bg-severity-high/10 text-severity-high border-severity-high/20'
                                : 'bg-severity-medium/10 text-severity-medium border-severity-medium/20'
                            }`}
                          >
                            {finding.severity}
                          </span>
                          <span className="font-mono text-[11px] text-cyan-400">
                            {finding.type || finding.finding_type}
                          </span>
                        </div>

                        <h4 className="text-xs font-bold text-white">{finding.title}</h4>
                        <p className="text-[11px] text-slate-400 line-clamp-2">
                          {finding.description}
                        </p>

                        {finding.file_path && (
                          <div className="flex items-center gap-1 font-mono text-[10px] text-slate-400 pt-1">
                            <Code className="h-3 w-3 text-cyan-400" />
                            <span>{finding.file_path}:{finding.line_number}</span>
                          </div>
                        )}

                        <div className="pt-2">
                          <Link
                            href={`/dashboard/findings/${finding.id}`}
                            className="inline-flex items-center gap-1 text-[11px] font-semibold text-cyan-400 hover:text-cyan-300"
                          >
                            <span>Open Full Finding Detail</span>
                            <ExternalLink className="h-3 w-3" />
                          </Link>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
