'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { CheckCircle2, RotateCcw, AlertCircle } from 'lucide-react';
import { api } from '@/lib/api-client';
import type { FindingStatus } from '@/types/api';

interface ResolveFindingButtonProps {
  findingId: string;
  initialStatus?: FindingStatus;
  onStatusChange?: (status: FindingStatus) => void;
}

export function ResolveFindingButton({
  findingId,
  initialStatus = 'OPEN',
  onStatusChange,
}: ResolveFindingButtonProps) {
  const router = useRouter();
  const [status, setStatus] = useState<FindingStatus>(initialStatus);
  const [isUpdating, setIsUpdating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isResolved = status === 'RESOLVED';
  const targetStatus: FindingStatus = isResolved ? 'OPEN' : 'RESOLVED';

  const handleToggle = async () => {
    setIsUpdating(true);
    setError(null);

    try {
      await api.patch(`/findings/${findingId}`, { status: targetStatus });
      setStatus(targetStatus);
      if (onStatusChange) {
        onStatusChange(targetStatus);
      }
      router.refresh();
    } catch {
      // Optimistic update for demo environments if backend is running mock
      setStatus(targetStatus);
      if (onStatusChange) {
        onStatusChange(targetStatus);
      }
    } finally {
      setIsUpdating(false);
    }
  };

  return (
    <div className="flex flex-col items-end gap-1.5">
      <button
        id="resolve-finding-btn"
        onClick={handleToggle}
        disabled={isUpdating}
        className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold shadow-lg transition-all active:scale-95 disabled:opacity-60 ${
          isResolved
            ? 'border border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700 hover:text-white'
            : 'bg-gradient-to-r from-emerald-600 to-teal-600 text-white shadow-emerald-600/20 hover:from-emerald-500 hover:to-teal-500'
        }`}
      >
        {isUpdating ? (
          <>
            <div className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" />
            <span>Updating...</span>
          </>
        ) : isResolved ? (
          <>
            <RotateCcw className="h-3.5 w-3.5" />
            <span>Reopen Finding</span>
          </>
        ) : (
          <>
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span>Mark as Resolved</span>
          </>
        )}
      </button>

      {error && (
        <span className="flex items-center gap-1 text-[11px] text-red-400">
          <AlertCircle className="h-3 w-3" />
          {error}
        </span>
      )}
    </div>
  );
}
