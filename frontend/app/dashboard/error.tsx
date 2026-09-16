'use client';

import { AlertCircle, RefreshCw, Database } from 'lucide-react';

export default function DashboardError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center p-6 text-center">
      <div className="relative w-full max-w-lg rounded-2xl border border-red-500/30 bg-slate-900/90 p-8 shadow-2xl backdrop-blur-xl">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-red-500/10 text-red-400 border border-red-500/20">
          <AlertCircle className="h-7 w-7" />
        </div>

        <h2 className="mt-4 text-xl font-bold tracking-tight text-white">
          Failed to Load Dashboard Telemetry
        </h2>

        <p className="mt-2 text-xs text-slate-400 leading-relaxed">
          The dashboard encountered an issue while communicating with the backend analysis engine or aggregating query statistics.
        </p>

        {error?.message && (
          <div className="mt-4 rounded-lg bg-slate-950 p-3 text-left font-mono text-xs text-red-300 border border-slate-800 break-all">
            {error.message}
          </div>
        )}

        <div className="mt-6 flex flex-col sm:flex-row items-center justify-center gap-3">
          <button
            onClick={() => reset()}
            className="flex w-full sm:w-auto items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 px-5 py-2.5 text-xs font-bold text-white shadow-lg shadow-cyan-500/20 hover:from-cyan-400 hover:to-blue-500 transition"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Try Again</span>
          </button>

          <a
            href="/dashboard/projects"
            className="flex w-full sm:w-auto items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-800 px-4 py-2.5 text-xs font-semibold text-slate-300 hover:bg-slate-700 hover:text-white transition"
          >
            <Database className="h-3.5 w-3.5" />
            <span>Inspect Projects</span>
          </a>
        </div>
      </div>
    </div>
  );
}
