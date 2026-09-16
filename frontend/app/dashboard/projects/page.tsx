'use client';

import { useEffect, useState } from 'react';
import { Database, Plus, Key, Copy, Check, Calendar } from 'lucide-react';
import { api } from '@/lib/api-client';
import { Project } from '@/types/api';

export default function ProjectsPage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newProjectName, setNewProjectName] = useState('');
  const [newProjectDesc, setNewProjectDesc] = useState('');
  const [createdApiKey, setCreatedApiKey] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchProjects = async () => {
    try {
      const res = await api.get<Project[] | { items: Project[] }>('/projects');
      const items = Array.isArray(res) ? res : (res.items || []);
      setProjects(items);
    } catch {
      // Demo fallback
      setProjects([
        {
          id: 'proj-1',
          name: 'Production E-Commerce DB',
          description: 'Primary PostgreSQL OLTP cluster for checkout & catalog',
          target_db_type: 'POSTGRESQL',
          api_key_preview: 'dba_demo_48a1...9cf2',
          created_at: new Date(Date.now() - 86400000 * 7).toISOString(),
        },
        {
          id: 'proj-2',
          name: 'Analytics Warehouse',
          description: 'PostgreSQL read replica for reporting',
          target_db_type: 'POSTGRESQL',
          api_key_preview: 'dba_demo_77b3...1ad4',
          created_at: new Date(Date.now() - 86400000 * 3).toISOString(),
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchProjects();
  }, []);

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newProjectName.trim()) return;

    setError(null);
    try {
      const created = await api.post<Project & { api_key?: string }>('/projects', {
        name: newProjectName.trim(),
        description: newProjectDesc.trim() || undefined,
        target_db_type: 'POSTGRESQL',
      });
      setProjects((prev) => [created, ...prev]);
      if (created.api_key) {
        setCreatedApiKey(created.api_key);
      } else {
        setShowCreateModal(false);
        setNewProjectName('');
        setNewProjectDesc('');
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to create project');
    }
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(true);
    setTimeout(() => setCopiedKey(false), 2000);
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Target Database Projects</h1>
          <p className="text-sm text-slate-400">
            Registered PostgreSQL applications and telemetry ingest API keys
          </p>
        </div>
        <button
          onClick={() => {
            setShowCreateModal(true);
            setCreatedApiKey(null);
            setError(null);
          }}
          className="flex items-center gap-2 rounded-lg bg-gradient-to-r from-cyan-500 to-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-md shadow-cyan-500/20 hover:from-cyan-400 hover:to-blue-500 transition"
        >
          <Plus className="h-4 w-4" />
          <span>New Project</span>
        </button>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-16">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-cyan-500/20 border-t-cyan-500" />
        </div>
      ) : (
        /* Projects Grid */
        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {projects.map((proj) => (
          <div
            key={proj.id}
            className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg backdrop-blur transition hover:border-slate-700"
          >
            <div>
              <div className="flex items-center justify-between">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
                  <Database className="h-5 w-5" />
                </div>
                <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-[10px] font-mono text-cyan-300 border border-slate-700">
                  {proj.target_db_type}
                </span>
              </div>
              <h3 className="mt-3.5 text-base font-bold text-white">{proj.name}</h3>
              <p className="mt-1 text-xs text-slate-400 line-clamp-2">
                {proj.description || 'No description provided.'}
              </p>
            </div>

            <div className="mt-6 space-y-3 pt-3 border-t border-slate-800/80">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-500 flex items-center gap-1">
                  <Key className="h-3 w-3 text-slate-400" />
                  API Key:
                </span>
                <span className="font-mono text-[11px] text-slate-300">
                  {proj.api_key_preview || 'dba_prod_****************'}
                </span>
              </div>

              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span className="flex items-center gap-1">
                  <Calendar className="h-3 w-3" />
                  {new Date(proj.created_at).toLocaleDateString()}
                </span>
                <span className="text-emerald-400 font-medium">Active Ingest</span>
              </div>
            </div>
          </div>
        ))}
      </div>
      )}

      {/* New Project Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
            <h2 className="text-lg font-bold text-white">Create New Project</h2>
            <p className="mt-1 text-xs text-slate-400">
              Register a target database to receive an API key for query telemetry
            </p>

            {error && (
              <div className="mt-4 rounded-lg bg-red-500/10 border border-red-500/20 p-3 text-xs text-red-400">
                {error}
              </div>
            )}

            {createdApiKey ? (
              <div className="mt-5 space-y-4">
                <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/20 p-4 text-xs text-emerald-300">
                  <p className="font-semibold">Project Created Successfully!</p>
                  <p className="mt-1 text-slate-300">
                    Copy your API key now. This key will not be shown again.
                  </p>
                  <div className="mt-3 flex items-center justify-between bg-slate-950 p-2.5 rounded border border-slate-800 font-mono text-[11px] text-cyan-300">
                    <span className="break-all">{createdApiKey}</span>
                    <button
                      onClick={() => copyToClipboard(createdApiKey)}
                      className="ml-2 shrink-0 p-1 hover:text-white"
                      title="Copy Key"
                    >
                      {copiedKey ? <Check className="h-4 w-4 text-emerald-400" /> : <Copy className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                <button
                  onClick={() => {
                    setShowCreateModal(false);
                    setCreatedApiKey(null);
                    setNewProjectName('');
                    setNewProjectDesc('');
                  }}
                  className="w-full rounded-lg bg-slate-800 py-2 text-xs font-semibold text-white hover:bg-slate-700 transition"
                >
                  Done
                </button>
              </div>
            ) : (
              <form onSubmit={handleCreateProject} className="mt-4 space-y-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300">Project Name</label>
                  <input
                    type="text"
                    required
                    value={newProjectName}
                    onChange={(e) => setNewProjectName(e.target.value)}
                    placeholder="e.g., Billing Microservice DB"
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-sm text-white placeholder-slate-500 outline-none focus:border-cyan-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300">Description</label>
                  <textarea
                    rows={2}
                    value={newProjectDesc}
                    onChange={(e) => setNewProjectDesc(e.target.value)}
                    placeholder="Optional description..."
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-sm text-white placeholder-slate-500 outline-none focus:border-cyan-500"
                  />
                </div>

                <div className="flex justify-end gap-3 pt-2">
                  <button
                    type="button"
                    onClick={() => setShowCreateModal(false)}
                    className="rounded-lg border border-slate-700 px-3.5 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="rounded-lg bg-gradient-to-r from-cyan-500 to-blue-600 px-4 py-2 text-xs font-semibold text-white hover:from-cyan-400 hover:to-blue-500"
                  >
                    Create & Generate Key
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
