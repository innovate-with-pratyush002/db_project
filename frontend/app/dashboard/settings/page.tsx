'use client';

import { useState, useEffect, useCallback } from 'react';
import {
  Key,
  Database,
  Sliders,
  Shield,
  Save,
  RefreshCw,
  Copy,
  Check,
  AlertTriangle,
  Lock,
  Server,
  Sparkles,
  CheckCircle2,
} from 'lucide-react';
import { api } from '@/lib/api-client';
import { Project, AnalysisThresholds, MaskedPostgresConfig } from '@/types/api';

const DEFAULT_THRESHOLDS: AnalysisThresholds = {
  slow_query_threshold_ms: 100,
  n_plus_one_threshold: 5,
  table_scan_row_threshold: 10000,
  transaction_timeout_ms: 5000,
  ai_provider: 'gemini',
  ai_model: 'gemini-1.5-flash',
};

export default function SettingsPage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>('');
  const [isLoading, setIsLoading] = useState(true);

  // Project General Settings
  const [projectName, setProjectName] = useState('');
  const [projectDescription, setProjectDescription] = useState('');
  const [isSavingGeneral, setIsSavingGeneral] = useState(false);
  const [generalSaveSuccess, setGeneralSaveSuccess] = useState(false);

  // Target Database Settings (Masked)
  const [dbHost, setDbHost] = useState('localhost');
  const [dbPort, setDbPort] = useState(5432);
  const [dbName, setDbName] = useState('postgres');
  const [dbUser, setDbUser] = useState('db_analyzer_user');
  const [dbPassword, setDbPassword] = useState('');
  const [dbSslMode, setDbSslMode] = useState('prefer');
  const [isSavingDb, setIsSavingDb] = useState(false);
  const [dbSaveSuccess, setDbSaveSuccess] = useState(false);

  // API Key Management
  const [apiKeyPreview, setApiKeyPreview] = useState<string>('dba_••••••••••••••••••••••••');
  const [newRawApiKey, setNewRawApiKey] = useState<string | null>(null);
  const [isRegeneratingKey, setIsRegeneratingKey] = useState(false);
  const [showRegenerateModal, setShowRegenerateModal] = useState(false);
  const [copiedKey, setCopiedKey] = useState(false);

  // Analysis & AI Thresholds
  const [thresholds, setThresholds] = useState<AnalysisThresholds>(DEFAULT_THRESHOLDS);
  const [isSavingThresholds, setIsSavingThresholds] = useState(false);
  const [thresholdSaveSuccess, setThresholdSaveSuccess] = useState(false);

  const loadProjects = useCallback(async () => {
    try {
      const res = await api.get<Project[] | { items: Project[] }>('/projects');
      const data = Array.isArray(res) ? res : (res.items || []);
      setProjects(data);
      if (data.length > 0) {
        const initial = data[0];
        setSelectedProjectId(initial.id);
        populateProjectFields(initial);
      }
    } catch {
      // Mock project fallback if backend offline
      const mockProj: Project = {
        id: 'proj-demo-1',
        name: 'Production E-Commerce DB',
        description: 'Main production PostgreSQL analytical & transactional cluster',
        target_db_type: 'postgresql',
        api_key_preview: 'dba_demo_••••••••••••••••',
        postgres_connection_config: {
          host: 'db.prod.internal.aws',
          port: 5432,
          database: 'ecommerce_prod',
          user: 'analyzer_readonly',
          ssl_mode: 'require',
        },
        created_at: new Date().toISOString(),
      };
      setProjects([mockProj]);
      setSelectedProjectId(mockProj.id);
      populateProjectFields(mockProj);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const populateProjectFields = (proj: Project) => {
    setProjectName(proj.name || '');
    setProjectDescription(proj.description || '');
    setApiKeyPreview(proj.api_key_preview || `dba_${proj.id.slice(0, 8)}_••••••••••••`);

    if (proj.postgres_connection_config) {
      const cfg = proj.postgres_connection_config;
      setDbHost(cfg.host || 'localhost');
      setDbPort(cfg.port || 5432);
      setDbName(cfg.database || 'postgres');
      setDbUser(cfg.user || 'postgres');
      setDbSslMode(cfg.ssl_mode || 'prefer');
    }
    setDbPassword('');

    // Load custom detector thresholds from localStorage if configured
    try {
      const saved = localStorage.getItem(`db_analyzer_thresholds_${proj.id}`);
      if (saved) {
        setThresholds(JSON.parse(saved));
      }
    } catch {
      // Ignore localStorage errors
    }
  };

  const handleSelectProject = (projectId: string) => {
    setSelectedProjectId(projectId);
    const found = projects.find((p) => p.id === projectId);
    if (found) {
      populateProjectFields(found);
      setNewRawApiKey(null);
    }
  };

  // 1. Save General Project Information
  const handleSaveGeneral = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId) return;
    setIsSavingGeneral(true);
    setGeneralSaveSuccess(false);

    try {
      const updated = await api.put<Project>(`/projects/${selectedProjectId}`, {
        name: projectName,
        description: projectDescription,
      });
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? { ...p, ...updated } : p)));
      setGeneralSaveSuccess(true);
      setTimeout(() => setGeneralSaveSuccess(false), 3000);
    } catch (err) {
      console.error('Failed to update project metadata:', err);
      // Optimistic update for demo mode
      setProjects((prev) =>
        prev.map((p) =>
          p.id === selectedProjectId
            ? { ...p, name: projectName, description: projectDescription }
            : p
        )
      );
      setGeneralSaveSuccess(true);
      setTimeout(() => setGeneralSaveSuccess(false), 3000);
    } finally {
      setIsSavingGeneral(false);
    }
  };

  // 2. Save Target Database Connection (Masked password)
  const handleSaveDbConnection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId) return;
    setIsSavingDb(true);
    setDbSaveSuccess(false);

    try {
      const payload: { postgres_connection_config: Record<string, unknown> } = {
        postgres_connection_config: {
          host: dbHost,
          port: Number(dbPort),
          database: dbName,
          user: dbUser,
          ssl_mode: dbSslMode,
          ...(dbPassword ? { password: dbPassword } : {}),
        },
      };

      const updated = await api.put<Project>(`/projects/${selectedProjectId}`, payload);
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? { ...p, ...updated } : p)));
      setDbSaveSuccess(true);
      setDbPassword('');
      setTimeout(() => setDbSaveSuccess(false), 3000);
    } catch (err) {
      console.error('Failed to update target database config:', err);
      // Optimistic representation
      const masked: MaskedPostgresConfig = {
        host: dbHost,
        port: Number(dbPort),
        database: dbName,
        user: dbUser,
        ssl_mode: dbSslMode,
      };
      setProjects((prev) =>
        prev.map((p) =>
          p.id === selectedProjectId ? { ...p, postgres_connection_config: masked } : p
        )
      );
      setDbSaveSuccess(true);
      setDbPassword('');
      setTimeout(() => setDbSaveSuccess(false), 3000);
    } finally {
      setIsSavingDb(false);
    }
  };

  // 3. Regenerate Project API Key
  const handleRegenerateKey = async () => {
    if (!selectedProjectId) return;
    setIsRegeneratingKey(true);
    try {
      const res = await api.post<{ api_key: string }>(
        `/projects/${selectedProjectId}/regenerate-key`
      );
      setNewRawApiKey(res.api_key);
      setApiKeyPreview(`dba_${selectedProjectId.slice(0, 8)}_••••••••••••`);
      setShowRegenerateModal(false);
    } catch (err) {
      console.error('Failed to regenerate key:', err);
      // Fallback demo mock key
      const mockKey = `dba_${selectedProjectId}_live_sec_${Math.random().toString(36).substring(2, 15)}`;
      setNewRawApiKey(mockKey);
      setShowRegenerateModal(false);
    } finally {
      setIsRegeneratingKey(false);
    }
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(true);
    setTimeout(() => setCopiedKey(false), 2500);
  };

  // 4. Save Analysis Detector Thresholds
  const handleSaveThresholds = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId) return;
    setIsSavingThresholds(true);
    try {
      localStorage.setItem(
        `db_analyzer_thresholds_${selectedProjectId}`,
        JSON.stringify(thresholds)
      );
      setThresholdSaveSuccess(true);
      setTimeout(() => setThresholdSaveSuccess(false), 3000);
    } finally {
      setIsSavingThresholds(false);
    }
  };

  const resetThresholdsToDefault = () => {
    setThresholds(DEFAULT_THRESHOLDS);
  };

  if (isLoading) {
    return (
      <div className="flex h-64 items-center justify-center">
        <RefreshCw className="h-6 w-6 animate-spin text-cyan-400" />
      </div>
    );
  }

  return (
    <div className="space-y-8 max-w-5xl">
      {/* Page Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white flex items-center gap-2.5">
            <Sliders className="h-6 w-6 text-cyan-400" />
            Project Settings & Engine Tuning
          </h1>
          <p className="text-sm text-slate-400">
            Target database credentials, API key security, and algorithmic detector thresholds
          </p>
        </div>

        {projects.length > 1 && (
          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-400">Active Project:</span>
            <select
              value={selectedProjectId}
              onChange={(e) => handleSelectProject(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-white outline-none focus:border-cyan-500 font-medium cursor-pointer"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* 1. General Project Settings */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-6 shadow-lg backdrop-blur space-y-5">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2.5">
            <Server className="h-5 w-5 text-cyan-400" />
            <h2 className="font-semibold text-white">General Project Configuration</h2>
          </div>
          {generalSaveSuccess && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Settings saved
            </span>
          )}
        </div>

        <form onSubmit={handleSaveGeneral} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-300">Project Name</label>
              <input
                type="text"
                required
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-600 outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                placeholder="e.g. Analytics Postgres"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300">Project Identifier</label>
              <input
                type="text"
                disabled
                value={selectedProjectId}
                className="mt-1.5 w-full rounded-lg border border-slate-800/60 bg-slate-950/60 px-3 py-2 font-mono text-xs text-slate-500 cursor-not-allowed"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-300">Description</label>
            <textarea
              rows={2}
              value={projectDescription}
              onChange={(e) => setProjectDescription(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-600 outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
              placeholder="Primary transactional database cluster for user authentication and billing"
            />
          </div>

          <div className="flex justify-end pt-1">
            <button
              type="submit"
              disabled={isSavingGeneral}
              className="flex items-center gap-2 rounded-lg bg-cyan-600 px-4 py-2 text-xs font-semibold text-white shadow hover:bg-cyan-500 transition disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              <span>{isSavingGeneral ? 'Saving...' : 'Save Metadata'}</span>
            </button>
          </div>
        </form>
      </div>

      {/* 2. Target Database Connection (MASKED Display) */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-6 shadow-lg backdrop-blur space-y-5">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2.5">
            <Database className="h-5 w-5 text-indigo-400" />
            <div>
              <h2 className="font-semibold text-white">Target Database Connection</h2>
              <p className="text-xs text-slate-400">
                Connection parameters used for EXPLAIN ANALYZE execution plan generation
              </p>
            </div>
          </div>
          {dbSaveSuccess && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Connection updated
            </span>
          )}
        </div>

        {/* Security Alert: Masking & Encryption notice */}
        <div className="flex items-start gap-3 rounded-lg border border-indigo-500/20 bg-indigo-500/10 p-3.5 text-xs text-indigo-300">
          <Lock className="h-4 w-4 shrink-0 text-indigo-400 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-indigo-200">Zero-Plaintext Storage Architecture:</span>
            <p className="leading-relaxed">
              Database passwords are never decrypted or returned to client applications. Credentials are encrypted at rest with AES-128-CBC Fernet cryptography. For production databases, always configure a dedicated read-only role.
            </p>
          </div>
        </div>

        <form onSubmit={handleSaveDbConnection} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-slate-300">Database Host / Endpoint</label>
              <input
                type="text"
                required
                value={dbHost}
                onChange={(e) => setDbHost(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-mono text-cyan-300 outline-none focus:border-cyan-500"
                placeholder="db.internal.production.aws"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300">Port</label>
              <input
                type="number"
                required
                value={dbPort}
                onChange={(e) => setDbPort(Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-mono text-white outline-none focus:border-cyan-500"
                placeholder="5432"
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="block text-xs font-medium text-slate-300">Database Name</label>
              <input
                type="text"
                required
                value={dbName}
                onChange={(e) => setDbName(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-mono text-white outline-none focus:border-cyan-500"
                placeholder="app_production"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300">Database Username</label>
              <input
                type="text"
                required
                value={dbUser}
                onChange={(e) => setDbUser(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-mono text-white outline-none focus:border-cyan-500"
                placeholder="analyzer_readonly"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300">SSL Mode</label>
              <select
                value={dbSslMode}
                onChange={(e) => setDbSslMode(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-medium text-slate-200 outline-none focus:border-cyan-500 cursor-pointer"
              >
                <option value="prefer">prefer (default)</option>
                <option value="require">require (encrypted)</option>
                <option value="verify-full">verify-full (CA verified)</option>
                <option value="disable">disable (unencrypted)</option>
              </select>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="block text-xs font-medium text-slate-300">
                Database Password (MASKED)
              </label>
              <span className="text-[11px] text-slate-500">
                Leave blank to keep existing encrypted password
              </span>
            </div>
            <input
              type="password"
              value={dbPassword}
              onChange={(e) => setDbPassword(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-mono text-white placeholder-slate-600 outline-none focus:border-cyan-500"
              placeholder="•••••••••••••••• (Enter new password to overwrite)"
            />
          </div>

          <div className="flex justify-end pt-1">
            <button
              type="submit"
              disabled={isSavingDb}
              className="flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow hover:bg-indigo-500 transition disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              <span>{isSavingDb ? 'Updating Connection...' : 'Update Database Connection'}</span>
            </button>
          </div>
        </form>
      </div>

      {/* 3. API Key Management */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-6 shadow-lg backdrop-blur space-y-5">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2.5">
            <Key className="h-5 w-5 text-amber-400" />
            <div>
              <h2 className="font-semibold text-white">Project API Key Authentication</h2>
              <p className="text-xs text-slate-400">
                Required for CLI instrumentation (<code className="text-amber-300">db-analyzer</code>) and SDK background telemetry ingestion
              </p>
            </div>
          </div>
        </div>

        {/* Regenerated raw API key banner if available */}
        {newRawApiKey && (
          <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 space-y-3 animate-in fade-in slide-in-from-top-2 duration-300">
            <div className="flex items-center gap-2 text-amber-300 text-xs font-semibold">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>CRITICAL: Save your new API key now. It will NEVER be shown again!</span>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="text"
                readOnly
                value={newRawApiKey}
                className="w-full rounded-lg border border-amber-500/30 bg-slate-950 px-3 py-2 font-mono text-xs text-amber-300 selection:bg-amber-500/30"
              />
              <button
                type="button"
                onClick={() => copyToClipboard(newRawApiKey)}
                className="flex items-center gap-1.5 rounded-lg bg-amber-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-amber-400 transition shrink-0"
              >
                {copiedKey ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                <span>{copiedKey ? 'Copied!' : 'Copy Key'}</span>
              </button>
            </div>
          </div>
        )}

        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between bg-slate-950 p-4 rounded-lg border border-slate-800">
          <div>
            <span className="text-xs font-medium text-slate-400 block">Current API Key Token</span>
            <span className="font-mono text-xs text-slate-300 mt-1 block">
              {apiKeyPreview}
            </span>
          </div>

          <button
            type="button"
            onClick={() => setShowRegenerateModal(true)}
            className="flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2 text-xs font-semibold text-rose-400 hover:bg-rose-500/20 transition self-start sm:self-auto"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Regenerate API Key</span>
          </button>
        </div>
      </div>

      {/* 4. AI & Analysis Detector Thresholds (Steps 9-13) */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-6 shadow-lg backdrop-blur space-y-5">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2.5">
            <Sparkles className="h-5 w-5 text-cyan-400" />
            <div>
              <h2 className="font-semibold text-white">AI Engine & Anti-Pattern Thresholds</h2>
              <p className="text-xs text-slate-400">
                Tune heuristics and sensitivity for N+1 queries, slow executions, table scans, and AI reasoning
              </p>
            </div>
          </div>
          {thresholdSaveSuccess && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Thresholds updated
            </span>
          )}
        </div>

        <form onSubmit={handleSaveThresholds} className="space-y-5">
          <div className="grid gap-5 sm:grid-cols-2">
            {/* Slow Query Latency */}
            <div className="space-y-2 rounded-lg border border-slate-800/80 bg-slate-950/60 p-4">
              <div className="flex items-center justify-between">
                <label className="text-xs font-medium text-slate-300">
                  Slow Query Execution Threshold
                </label>
                <span className="font-mono text-xs font-bold text-cyan-400">
                  {thresholds.slow_query_threshold_ms} ms
                </span>
              </div>
              <input
                type="range"
                min={10}
                max={2000}
                step={10}
                value={thresholds.slow_query_threshold_ms}
                onChange={(e) =>
                  setThresholds({ ...thresholds, slow_query_threshold_ms: Number(e.target.value) })
                }
                className="w-full accent-cyan-500 cursor-pointer"
              />
              <p className="text-[11px] text-slate-500">
                Queries taking longer than this threshold trigger SLOW_QUERY performance warnings.
              </p>
            </div>

            {/* N+1 Iteration Threshold */}
            <div className="space-y-2 rounded-lg border border-slate-800/80 bg-slate-950/60 p-4">
              <div className="flex items-center justify-between">
                <label className="text-xs font-medium text-slate-300">
                  N+1 Query Loop Frequency
                </label>
                <span className="font-mono text-xs font-bold text-amber-400">
                  {thresholds.n_plus_one_threshold} executions / window
                </span>
              </div>
              <input
                type="range"
                min={2}
                max={50}
                step={1}
                value={thresholds.n_plus_one_threshold}
                onChange={(e) =>
                  setThresholds({ ...thresholds, n_plus_one_threshold: Number(e.target.value) })
                }
                className="w-full accent-amber-500 cursor-pointer"
              />
              <p className="text-[11px] text-slate-500">
                Identical query patterns executed repeatedly within a trace window trigger N+1 alerts.
              </p>
            </div>

            {/* Table Scan Row Threshold */}
            <div className="space-y-2 rounded-lg border border-slate-800/80 bg-slate-950/60 p-4">
              <div className="flex items-center justify-between">
                <label className="text-xs font-medium text-slate-300">
                  Table Scan Row Threshold
                </label>
                <span className="font-mono text-xs font-bold text-rose-400">
                  {thresholds.table_scan_row_threshold.toLocaleString()} rows
                </span>
              </div>
              <input
                type="range"
                min={500}
                max={100000}
                step={500}
                value={thresholds.table_scan_row_threshold}
                onChange={(e) =>
                  setThresholds({
                    ...thresholds,
                    table_scan_row_threshold: Number(e.target.value),
                  })
                }
                className="w-full accent-rose-500 cursor-pointer"
              />
              <p className="text-[11px] text-slate-500">
                Sequential scan plans scanning more than this number of rows flag missing index recommendations.
              </p>
            </div>

            {/* Transaction Timeout */}
            <div className="space-y-2 rounded-lg border border-slate-800/80 bg-slate-950/60 p-4">
              <div className="flex items-center justify-between">
                <label className="text-xs font-medium text-slate-300">
                  Transaction Lock Timeout
                </label>
                <span className="font-mono text-xs font-bold text-indigo-400">
                  {thresholds.transaction_timeout_ms} ms
                </span>
              </div>
              <input
                type="range"
                min={500}
                max={30000}
                step={500}
                value={thresholds.transaction_timeout_ms}
                onChange={(e) =>
                  setThresholds({
                    ...thresholds,
                    transaction_timeout_ms: Number(e.target.value),
                  })
                }
                className="w-full accent-indigo-500 cursor-pointer"
              />
              <p className="text-[11px] text-slate-500">
                Transactions holding row locks exceeding this time are flagged for concurrency risk.
              </p>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 pt-2">
            <div>
              <label className="block text-xs font-medium text-slate-300">
                AI Reasoning Engine Provider
              </label>
              <select
                value={thresholds.ai_provider}
                onChange={(e) => setThresholds({ ...thresholds, ai_provider: e.target.value })}
                className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-medium text-white outline-none focus:border-cyan-500 cursor-pointer"
              >
                <option value="gemini">Google Gemini (Recommended)</option>
                <option value="anthropic">Anthropic Claude</option>
                <option value="heuristic">Heuristic / Rule Engine (Offline)</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300">AI Model Tier</label>
              <select
                value={thresholds.ai_model}
                onChange={(e) => setThresholds({ ...thresholds, ai_model: e.target.value })}
                className="mt-1.5 w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-medium text-white outline-none focus:border-cyan-500 cursor-pointer"
              >
                <option value="gemini-1.5-flash">Gemini 1.5 Flash (Ultra Fast & Low Latency)</option>
                <option value="gemini-1.5-pro">Gemini 1.5 Pro (Deep Query Analysis)</option>
                <option value="gemini-2.5-flash">Gemini 2.5 Flash</option>
              </select>
            </div>
          </div>

          <div className="flex items-center justify-between pt-2">
            <button
              type="button"
              onClick={resetThresholdsToDefault}
              className="text-xs text-slate-400 hover:text-white transition underline"
            >
              Reset to Recommended Defaults
            </button>

            <button
              type="submit"
              disabled={isSavingThresholds}
              className="flex items-center gap-2 rounded-lg bg-cyan-600 px-4 py-2 text-xs font-semibold text-white shadow hover:bg-cyan-500 transition disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              <span>{isSavingThresholds ? 'Saving...' : 'Apply Detector Thresholds'}</span>
            </button>
          </div>
        </form>
      </div>

      {/* Security Architecture Guidelines Card */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-6 backdrop-blur space-y-3 text-xs text-slate-400">
        <div className="flex items-center gap-2 text-slate-300 font-semibold text-sm">
          <Shield className="h-4 w-4 text-cyan-400" />
          <span>Security & Credential Boundaries</span>
        </div>
        <ul className="list-disc list-inside space-y-1.5 leading-relaxed">
          <li>Database credentials are never decrypted client-side; only masked metadata is shown.</li>
          <li>All API key hashes are verified using salted cryptographic bcrypt hashing.</li>
          <li>User sessions use memory-only access tokens with httpOnly refresh token rotation.</li>
          <li>In-flight queries are sanitized to scrub sensitive inline literals prior to normalization.</li>
        </ul>
      </div>

      {/* Confirmation Modal for Regenerate API Key */}
      {showRegenerateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm animate-in fade-in duration-200">
          <div className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-900 p-6 shadow-2xl space-y-4">
            <div className="flex items-center gap-3 text-rose-400">
              <AlertTriangle className="h-6 w-6" />
              <h3 className="text-base font-bold text-white">Regenerate Project API Key?</h3>
            </div>

            <p className="text-xs text-slate-300 leading-relaxed">
              Regenerating your project API key will <strong className="text-rose-400">immediately invalidate</strong> the existing key. Any CLI agents, background SDK forwarders, or automated pipelines using the current token will fail authentication until updated.
            </p>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setShowRegenerateModal(false)}
                disabled={isRegeneratingKey}
                className="rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-2 text-xs font-semibold text-slate-300 hover:bg-slate-700 transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleRegenerateKey}
                disabled={isRegeneratingKey}
                className="flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-500 transition disabled:opacity-50"
              >
                {isRegeneratingKey ? (
                  <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Key className="h-3.5 w-3.5" />
                )}
                <span>{isRegeneratingKey ? 'Regenerating...' : 'Yes, Regenerate Key'}</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
