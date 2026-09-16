'use client';

import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  ReferenceLine,
} from 'recharts';
import { AnalysisRun } from '@/types/api';
import { TrendingUp, Activity } from 'lucide-react';

interface HealthTrendChartProps {
  runs: AnalysisRun[];
}

interface ChartDataPoint {
  id: string;
  runLabel: string;
  dateStr: string;
  score: number;
  queries: number;
  findings: number;
}

export function HealthTrendChart({ runs }: HealthTrendChartProps) {
  // Filter for runs that have health_score and sort chronologically (oldest to newest)
  const chartData: ChartDataPoint[] = runs
    .filter((r) => r.health_score !== null && r.health_score !== undefined && r.status === 'COMPLETED')
    .sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime())
    .map((r, idx) => ({
      id: r.id,
      runLabel: `Run #${idx + 1}`,
      dateStr: new Date(r.created_at).toLocaleDateString(undefined, {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      }),
      score: Math.round(r.health_score ?? 0),
      queries: r.total_queries ?? r.total_queries_analyzed ?? 0,
      findings: r.findings_count ?? 0,
    }));

  if (chartData.length === 0) {
    return (
      <div className="flex h-64 flex-col items-center justify-center rounded-xl border border-slate-800 bg-slate-900/60 p-6 text-center backdrop-blur">
        <Activity className="h-10 w-10 text-slate-600 mb-2 animate-pulse" />
        <p className="text-sm font-medium text-slate-300">No Completed Analysis Runs Yet</p>
        <p className="text-xs text-slate-500 mt-1 max-w-sm">
          Run your first automated database diagnostics to begin tracking health scores over time.
        </p>
      </div>
    );
  }

  const latestScore = chartData[chartData.length - 1].score;
  const initialScore = chartData[0].score;
  const netDelta = latestScore - initialScore;

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg backdrop-blur space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <TrendingUp className="h-5 w-5 text-cyan-400" />
          <h2 className="text-base font-semibold text-white">Health Score Trajectory</h2>
        </div>
        <div className="flex items-center gap-4 text-xs">
          <div className="flex items-center gap-1.5">
            <span className="text-slate-400">Current:</span>
            <span
              className={`font-bold ${
                latestScore >= 80
                  ? 'text-emerald-400'
                  : latestScore >= 60
                  ? 'text-amber-400'
                  : 'text-rose-400'
              }`}
            >
              {latestScore}/100
            </span>
          </div>
          {chartData.length > 1 && (
            <div className="flex items-center gap-1">
              <span className="text-slate-400">Overall Trend:</span>
              <span
                className={`font-semibold ${
                  netDelta >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {netDelta >= 0 ? `+${netDelta}` : netDelta} pts
              </span>
            </div>
          )}
        </div>
      </div>

      <div className="h-64 w-full pt-2">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData} margin={{ top: 10, right: 20, left: -20, bottom: 0 }}>
            <defs>
              <linearGradient id="scoreLineGlow" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#06b6d4" />
                <stop offset="100%" stopColor="#10b981" />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#334155" strokeDasharray="3 3" opacity={0.25} vertical={false} />
            <XAxis
              dataKey="runLabel"
              stroke="#64748b"
              fontSize={11}
              tickLine={false}
              axisLine={{ stroke: '#334155' }}
            />
            <YAxis
              domain={[0, 100]}
              stroke="#64748b"
              fontSize={11}
              tickLine={false}
              axisLine={{ stroke: '#334155' }}
              ticks={[0, 25, 50, 75, 100]}
            />
            <Tooltip
              content={({ active, payload }) => {
                if (active && payload && payload.length) {
                  const data = payload[0].payload as ChartDataPoint;
                  return (
                    <div className="rounded-lg border border-slate-700 bg-slate-950/95 p-3 shadow-xl backdrop-blur text-xs">
                      <div className="font-semibold text-white mb-1.5 flex items-center justify-between gap-4">
                        <span>{data.runLabel}</span>
                        <span className="text-[10px] font-normal text-slate-400">{data.dateStr}</span>
                      </div>
                      <div className="space-y-1">
                        <div className="flex justify-between gap-3 text-slate-300">
                          <span className="text-slate-400">Health Score:</span>
                          <span
                            className={`font-bold ${
                              data.score >= 80
                                ? 'text-emerald-400'
                                : data.score >= 60
                                ? 'text-amber-400'
                                : 'text-rose-400'
                            }`}
                          >
                            {data.score} / 100
                          </span>
                        </div>
                        <div className="flex justify-between gap-3 text-slate-300">
                          <span className="text-slate-400">Queries Analyzed:</span>
                          <span className="font-mono text-cyan-300">{data.queries.toLocaleString()}</span>
                        </div>
                        <div className="flex justify-between gap-3 text-slate-300">
                          <span className="text-slate-400">Open Findings:</span>
                          <span className="font-mono text-amber-300">{data.findings}</span>
                        </div>
                      </div>
                    </div>
                  );
                }
                return null;
              }}
            />
            <ReferenceLine
              y={80}
              stroke="#10b981"
              strokeDasharray="4 4"
              opacity={0.5}
              label={{
                value: 'Healthy (80)',
                fill: '#10b981',
                fontSize: 10,
                position: 'insideTopRight',
              }}
            />
            <ReferenceLine
              y={60}
              stroke="#f59e0b"
              strokeDasharray="4 4"
              opacity={0.4}
              label={{
                value: 'At Risk (60)',
                fill: '#f59e0b',
                fontSize: 10,
                position: 'insideTopRight',
              }}
            />
            <Line
              type="monotone"
              dataKey="score"
              stroke="url(#scoreLineGlow)"
              strokeWidth={3}
              dot={{ fill: '#06b6d4', r: 4, strokeWidth: 2, stroke: '#0f172a' }}
              activeDot={{ fill: '#10b981', r: 6, stroke: '#ffffff', strokeWidth: 2 }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
