import { ShieldCheck, AlertTriangle, ShieldAlert, Sparkles } from 'lucide-react';

interface HealthScoreGaugeProps {
  score: number;
  lastUpdated?: string | null;
}

export function HealthScoreGauge({ score, lastUpdated }: HealthScoreGaugeProps) {
  // Normalize score to 0 - 100 range
  const normalizedScore = Math.max(0, Math.min(100, score));

  // Determine severity category and visual styling
  const isHealthy = normalizedScore >= 80;
  const isMedium = normalizedScore >= 60 && normalizedScore < 80;

  const strokeColor = isHealthy ? '#10b981' : isMedium ? '#f59e0b' : '#ef4444';
  const glowClass = isHealthy
    ? 'shadow-emerald-500/20 from-emerald-500/10'
    : isMedium
    ? 'shadow-amber-500/20 from-amber-500/10'
    : 'shadow-red-500/20 from-red-500/10';

  const badgeText = isHealthy
    ? 'Optimal Database Health'
    : isMedium
    ? 'Degraded Performance'
    : 'Critical Attention Required';

  const badgeBg = isHealthy
    ? 'bg-severity-healthy/10 text-severity-healthy border-severity-healthy/20'
    : isMedium
    ? 'bg-severity-medium/10 text-severity-medium border-severity-medium/20'
    : 'bg-severity-high/10 text-severity-high border-severity-high/20';

  const StatusIcon = isHealthy ? ShieldCheck : isMedium ? AlertTriangle : ShieldAlert;

  // SVG circular arc calculations
  const size = 180;
  const strokeWidth = 14;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (normalizedScore / 100) * circumference;

  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-xl backdrop-blur-xl transition hover:border-slate-700/80">
      {/* Glow highlight */}
      <div className={`absolute -right-10 -top-10 h-40 w-40 rounded-full bg-gradient-to-br ${glowClass} blur-3xl`} />

      <div className="flex items-center justify-between border-b border-slate-800/80 pb-4">
        <div className="flex items-center gap-2">
          <div className={`flex h-8 w-8 items-center justify-center rounded-lg border ${badgeBg}`}>
            <StatusIcon className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold tracking-tight text-white">Database Health Score</h2>
            <p className="text-[11px] text-slate-400">Autonomous diagnostic index</p>
          </div>
        </div>
        <div className="flex items-center gap-1 rounded-full bg-slate-800/80 px-2.5 py-1 text-[10px] font-medium text-slate-300 border border-slate-700">
          <Sparkles className="h-3 w-3 text-cyan-400" />
          <span>AI Evaluated</span>
        </div>
      </div>

      <div className="mt-6 flex flex-col items-center justify-center">
        {/* SVG Circular Progress Ring */}
        <div className="relative flex items-center justify-center">
          <svg
            width={size}
            height={size}
            className="-rotate-90 transform"
            aria-label={`Database health score: ${normalizedScore} out of 100`}
          >
            {/* Background Track */}
            <circle
              cx={size / 2}
              cy={size / 2}
              r={radius}
              stroke="#1e293b"
              strokeWidth={strokeWidth}
              fill="transparent"
            />
            {/* Animated Progress Fill */}
            <circle
              cx={size / 2}
              cy={size / 2}
              r={radius}
              stroke={strokeColor}
              strokeWidth={strokeWidth}
              strokeDasharray={circumference}
              strokeDashoffset={strokeDashoffset}
              strokeLinecap="round"
              fill="transparent"
              style={{
                transition: 'stroke-dashoffset 0.8s cubic-bezier(0.4, 0, 0.2, 1)',
              }}
            />
          </svg>

          {/* Central Score Display */}
          <div className="absolute flex flex-col items-center justify-center text-center">
            <span
              className="text-4xl font-extrabold tracking-tight"
              style={{ color: strokeColor }}
            >
              {normalizedScore.toFixed(0)}
            </span>
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              out of 100
            </span>
          </div>
        </div>

        {/* Rating Badge */}
        <div className={`mt-5 inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${badgeBg}`}>
          <span className="h-1.5 w-1.5 rounded-full bg-current" />
          <span>{badgeText}</span>
        </div>

        {lastUpdated && (
          <p className="mt-2 text-[11px] text-slate-500">
            Last evaluated: {new Date(lastUpdated).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </p>
        )}
      </div>
    </div>
  );
}
