'use client';

import { useState } from 'react';
import { ChevronDown, ChevronUp, Copy, Check, Eye } from 'lucide-react';
import { CodeBlock } from '@/components/CodeBlock';

interface ExecutionPlanViewerProps {
  planData?: Record<string, unknown> | string | null;
  rawPlan?: string | null;
}

export function ExecutionPlanViewer({ planData, rawPlan }: ExecutionPlanViewerProps) {
  const [isExpanded, setIsExpanded] = useState(false);
  const [copied, setCopied] = useState(false);

  // Format content for display
  let formattedJson = '';
  if (planData) {
    formattedJson = typeof planData === 'string'
      ? planData
      : JSON.stringify(planData, null, 2);
  } else if (rawPlan) {
    formattedJson = rawPlan;
  } else {
    formattedJson = JSON.stringify(
      {
        Plan: {
          'Node Type': 'Seq Scan',
          'Relation Name': 'payments',
          'Startup Cost': 0.0,
          'Total Cost': 48920.12,
          'Plan Rows': 2400000,
          'Plan Width': 64,
          'Actual Startup Time': 0.042,
          'Actual Total Time': 342.15,
          'Actual Rows': 18,
          'Actual Loops': 1,
          Filter: '((customer_id = $1) AND (status = $2))',
          'Rows Removed by Filter': 2399982,
          'Shared Hit Blocks': 12450,
        },
        'Planning Time': 0.185,
        'Execution Time': 342.31,
      },
      null,
      2
    );
  }

  const handleCopy = (e: React.MouseEvent) => {
    e.stopPropagation();
    navigator.clipboard.writeText(formattedJson);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/90 shadow-xl backdrop-blur">
      {/* Clickable Header Accordion */}
      <div
        onClick={() => setIsExpanded(!isExpanded)}
        className="flex cursor-pointer items-center justify-between border-b border-slate-800/80 bg-slate-900/60 p-4 transition hover:bg-slate-800/40"
      >
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
            <Eye className="h-4 w-4" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-white">PostgreSQL Execution Plan</h3>
            <p className="text-[11px] text-slate-400">
              EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) telemetry
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={handleCopy}
            className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-300 hover:bg-slate-700 hover:text-white transition"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-400" />
                <span className="text-emerald-400">Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy JSON</span>
              </>
            )}
          </button>

          <button
            className="p-1 text-slate-400 hover:text-white transition"
            aria-label={isExpanded ? 'Collapse plan' : 'Expand plan'}
          >
            {isExpanded ? <ChevronUp className="h-5 w-5" /> : <ChevronDown className="h-5 w-5" />}
          </button>
        </div>
      </div>

      {/* Collapsible Content */}
      {isExpanded && (
        <div className="p-4 bg-slate-950/80">
          <CodeBlock
            code={formattedJson}
            language="json"
            title="EXPLAIN (ANALYZE, BUFFERS)"
            showLineNumbers={true}
          />
        </div>
      )}
    </div>
  );
}
