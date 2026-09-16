'use client';

import { useState } from 'react';
import {
  Sparkles,
  Lightbulb,
  FileCode,
  Database,
  Hash,
  Scale,
  Code,
  Activity,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { CodeBlock } from '@/components/CodeBlock';
import { ExecutionPlanViewer } from '@/components/ExecutionPlanViewer';
import type { FindingDetail, SeverityLevel } from '@/types/api';

interface PublicFindingCardProps {
  finding: FindingDetail;
  defaultExpanded?: boolean;
}

const SEVERITY_STYLES: Record<
  SeverityLevel,
  { badge: string; border: string; glow: string; text: string }
> = {
  HIGH: {
    badge: 'bg-red-500/10 text-red-400 border-red-500/30',
    border: 'border-red-900/40 hover:border-red-700/60',
    glow: 'from-red-500/10',
    text: 'text-red-400',
  },
  MEDIUM: {
    badge: 'bg-amber-500/10 text-amber-400 border-amber-500/30',
    border: 'border-amber-900/40 hover:border-amber-700/60',
    glow: 'from-amber-500/10',
    text: 'text-amber-400',
  },
  LOW: {
    badge: 'bg-blue-500/10 text-blue-400 border-blue-500/30',
    border: 'border-blue-900/40 hover:border-blue-700/60',
    glow: 'from-blue-500/10',
    text: 'text-blue-400',
  },
};

export function PublicFindingCard({
  finding,
  defaultExpanded = true,
}: PublicFindingCardProps) {
  const [isExpanded, setIsExpanded] = useState(defaultExpanded);

  const severityStyle =
    SEVERITY_STYLES[finding.severity] || SEVERITY_STYLES.LOW;

  const queryCount =
    finding.details_json?.query_count ??
    finding.details_json?.occurrence_count;

  const table = finding.details_json?.table as string | undefined;
  const column = finding.details_json?.column as string | undefined;

  const projectedScale =
    finding.details_json?.projected_scale as string | undefined;

  const explanation =
    finding.explanation ||
    finding.ai_explanations?.[0]?.explanation_text;

  const impactText = finding.ai_explanations?.[0]?.impact_text;

  const recommendation =
    finding.recommendation ||
    finding.recommendations?.[0]?.recommendation_text;

  const suggestedCode =
    finding.recommendations?.[0]?.suggested_code;

  const hasExecutionPlan = Boolean(
    finding.details_json?.execution_plan || finding.details_json?.raw_plan
  );

  return (
    <div
      className={`relative overflow-hidden rounded-2xl border bg-slate-900/90 shadow-xl backdrop-blur-xl transition-all ${severityStyle.border}`}
    >
      {/* Glow highlight */}
      <div
        className={`pointer-events-none absolute -right-20 -top-20 h-48 w-48 rounded-full bg-gradient-to-br ${severityStyle.glow} blur-3xl`}
      />

      {/* Card Header (Clickable Toggle) */}
      <div
        onClick={() => setIsExpanded(!isExpanded)}
        className="flex cursor-pointer flex-col gap-4 border-b border-slate-800/80 p-5 transition hover:bg-slate-800/30 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="flex flex-wrap items-center gap-3">
          <span
            className={`rounded-full px-3 py-1 text-xs font-black uppercase tracking-wider border ${severityStyle.badge}`}
          >
            {finding.severity}
          </span>

          <span className="rounded-full bg-slate-800 px-3 py-1 font-mono text-xs font-bold text-cyan-400 border border-slate-700">
            {finding.type.replace(/_/g, ' ')}
          </span>

          {finding.file_path && (
            <span className="flex items-center gap-1.5 font-mono text-xs text-slate-400">
              <FileCode className="h-3.5 w-3.5 text-slate-500" />
              <span>{finding.file_path}</span>
              {finding.line_number && (
                <span className="text-cyan-400 font-bold">:{finding.line_number}</span>
              )}
            </span>
          )}
        </div>

        <div className="flex items-center gap-3 self-end sm:self-center">
          <span className="text-xs font-medium text-slate-400">
            {isExpanded ? 'Collapse Details' : 'Expand Details'}
          </span>
          <button
            type="button"
            className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-700 bg-slate-800 text-slate-300 transition hover:bg-slate-700"
            aria-label={isExpanded ? 'Collapse finding' : 'Expand finding'}
          >
            {isExpanded ? (
              <ChevronUp className="h-4 w-4" />
            ) : (
              <ChevronDown className="h-4 w-4" />
            )}
          </button>
        </div>
      </div>

      {/* Expanded Content Body */}
      {isExpanded && (
        <div className="space-y-6 p-6">
          {/* Quick Diagnostics Stats Grid */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {/* Target Location */}
            <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-400">
                <FileCode className="h-4 w-4 text-cyan-400" />
                <span>Source Location</span>
              </div>
              <p className="mt-1.5 truncate font-mono text-xs font-bold text-white">
                {finding.file_path || 'Inline / Dynamic'}
              </p>
              <p className="text-[11px] text-slate-500">
                Line: <span className="font-mono text-cyan-300">{finding.line_number ?? '—'}</span>
              </p>
            </div>

            {/* Target Table & Column */}
            {(table || column) && (
              <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
                <div className="flex items-center gap-2 text-xs font-semibold text-slate-400">
                  <Database className="h-4 w-4 text-blue-400" />
                  <span>Target Entity</span>
                </div>
                <p className="mt-1.5 truncate font-mono text-xs font-bold text-white">
                  {table || 'Unknown table'}
                </p>
                <p className="text-[11px] text-slate-500">
                  Column: <span className="font-mono text-slate-300">{column || '—'}</span>
                </p>
              </div>
            )}

            {/* Query Volume */}
            {queryCount !== undefined && (
              <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
                <div className="flex items-center gap-2 text-xs font-semibold text-slate-400">
                  <Hash className="h-4 w-4 text-yellow-400" />
                  <span>Query Executions</span>
                </div>
                <p className="mt-1.5 font-mono text-lg font-black text-white">
                  {queryCount.toLocaleString()} calls
                </p>
                <p className="text-[11px] text-slate-500">Identified in this run</p>
              </div>
            )}
          </div>

          {/* Projected Scale Impact Banner */}
          {projectedScale && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-4">
              <div className="flex items-start gap-3">
                <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/20">
                  <Scale className="h-3.5 w-3.5" />
                </div>
                <div className="space-y-1">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-amber-400">
                    Projected Scale Impact
                  </h4>
                  <p className="font-mono text-xs text-slate-300 leading-relaxed">
                    {projectedScale}
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* "Why is this a problem?" Section (AI Explanation) */}
          {explanation && (
            <div className="rounded-xl border border-slate-800/80 bg-slate-950/70 p-5 space-y-3">
              <div className="flex items-center gap-2 text-cyan-400">
                <Sparkles className="h-4 w-4" />
                <h3 className="text-sm font-bold text-white">Why is this a problem?</h3>
              </div>
              <p className="text-xs text-slate-300 leading-relaxed">
                {explanation}
              </p>

              {impactText && (
                <div className="mt-3 rounded-lg bg-slate-900/90 p-3 border border-slate-800/90 space-y-1">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-400">
                    Production Impact
                  </span>
                  <p className="text-xs text-slate-400 leading-relaxed">
                    {impactText}
                  </p>
                </div>
              )}
            </div>
          )}

          {/* "Recommended Solution" Section */}
          {recommendation && (
            <div className="rounded-xl border border-slate-800/80 bg-slate-950/70 p-5 space-y-3">
              <div className="flex items-center gap-2 text-emerald-400">
                <Lightbulb className="h-4 w-4" />
                <h3 className="text-sm font-bold text-white">Recommended Solution</h3>
              </div>
              <p className="text-xs text-slate-300 leading-relaxed">
                {recommendation}
              </p>
            </div>
          )}

          {/* Suggested Code Fix Section */}
          {suggestedCode && (
            <div className="space-y-2.5">
              <div className="flex items-center gap-2 text-white">
                <Code className="h-4 w-4 text-cyan-400" />
                <h3 className="text-sm font-bold">Suggested Code Fix</h3>
              </div>
              <CodeBlock
                code={suggestedCode}
                language={finding.file_path?.endsWith('.py') ? 'python' : 'sql'}
                title={
                  finding.file_path
                    ? `Suggested Fix: ${finding.file_path}`
                    : 'Remediation Script'
                }
                showLineNumbers={true}
              />
            </div>
          )}

          {/* Raw Execution Plan Telemetry */}
          {hasExecutionPlan && (
            <div className="space-y-2.5">
              <div className="flex items-center gap-2 text-white">
                <Activity className="h-4 w-4 text-blue-400" />
                <h3 className="text-sm font-bold">Execution Plan & Buffer Telemetry</h3>
              </div>
              <ExecutionPlanViewer
                planData={finding.details_json?.execution_plan}
                rawPlan={finding.details_json?.raw_plan}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
