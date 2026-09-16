'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { Play, CheckCircle2, AlertCircle } from 'lucide-react';
import { api } from '@/lib/api-client';

interface RunAnalysisButtonProps {
  projectId?: string | null;
}

export function RunAnalysisButton({ projectId }: RunAnalysisButtonProps) {
  const router = useRouter();
  const [isTriggering, setIsTriggering] = useState(false);
  const [notification, setNotification] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  const handleTrigger = async () => {
    if (!projectId) {
      setNotification({
        type: 'error',
        message: 'No active database project available to analyze.',
      });
      return;
    }

    setIsTriggering(true);
    setNotification(null);

    try {
      await api.post(`/projects/${projectId}/analyze`);
      setNotification({
        type: 'success',
        message: 'Analysis pipeline enqueued! Analyzing query patterns...',
      });

      // Refresh server components to fetch new telemetry
      router.refresh();

      setTimeout(() => {
        setNotification(null);
      }, 5000);
    } catch (err: unknown) {
      setNotification({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to trigger analysis run.',
      });
    } finally {
      setIsTriggering(false);
    }
  };

  return (
    <div className="relative flex items-center">
      <button
        id="run-analysis-btn"
        onClick={handleTrigger}
        disabled={isTriggering}
        className="group relative flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 px-4 py-2.5 text-xs font-bold text-white shadow-lg shadow-cyan-500/25 transition-all hover:from-cyan-400 hover:to-blue-500 hover:shadow-cyan-500/35 active:scale-95 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {isTriggering ? (
          <>
            <div className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white" />
            <span>Enqueuing Analysis...</span>
          </>
        ) : (
          <>
            <Play className="h-3.5 w-3.5 fill-current transition-transform group-hover:scale-110" />
            <span>Run New Analysis</span>
          </>
        )}
      </button>

      {/* Floating Status Notification Toast */}
      {notification && (
        <div
          role="status"
          className={`absolute right-0 top-12 z-50 flex items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-medium shadow-2xl backdrop-blur-md transition-all ${
            notification.type === 'success'
              ? 'border-emerald-500/30 bg-slate-900/95 text-emerald-400'
              : 'border-red-500/30 bg-slate-900/95 text-red-400'
          }`}
        >
          {notification.type === 'success' ? (
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          ) : (
            <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />
          )}
          <span className="whitespace-nowrap">{notification.message}</span>
        </div>
      )}
    </div>
  );
}
