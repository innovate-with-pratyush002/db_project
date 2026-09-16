import { Terminal, ShieldAlert, AlertTriangle, Activity, CheckCircle2 } from 'lucide-react';

interface StatCardsProps {
  totalQueries: number;
  highRiskCount: number;
  mediumRiskCount: number;
  lowRiskCount: number;
  healthyCount: number;
}

export function StatCards({
  totalQueries,
  highRiskCount,
  mediumRiskCount,
  lowRiskCount,
  healthyCount,
}: StatCardsProps) {
  const cards = [
    {
      label: 'Queries Analyzed',
      value: totalQueries.toLocaleString(),
      subtext: 'Normalized SQL fingerprints',
      icon: Terminal,
      borderClass: 'border-cyan-500/30 hover:border-cyan-500/60',
      bgClass: 'bg-cyan-500/5',
      textClass: 'text-cyan-400',
      iconBg: 'bg-cyan-500/10 text-cyan-400 border border-cyan-500/20',
    },
    {
      label: 'High Risk',
      value: highRiskCount.toLocaleString(),
      subtext: 'Critical bottlenecks',
      icon: ShieldAlert,
      borderClass: 'border-severity-high/30 hover:border-severity-high/60',
      bgClass: 'bg-severity-high/5',
      textClass: 'text-severity-high',
      iconBg: 'bg-severity-high/10 text-severity-high border border-severity-high/20',
    },
    {
      label: 'Medium Risk',
      value: mediumRiskCount.toLocaleString(),
      subtext: 'Suboptimal query plans',
      icon: AlertTriangle,
      borderClass: 'border-severity-medium/30 hover:border-severity-medium/60',
      bgClass: 'bg-severity-medium/5',
      textClass: 'text-severity-medium',
      iconBg: 'bg-severity-medium/10 text-severity-medium border border-severity-medium/20',
    },
    {
      label: 'Low Risk',
      value: lowRiskCount.toLocaleString(),
      subtext: 'Minor schema hygiene',
      icon: Activity,
      borderClass: 'border-severity-low/30 hover:border-severity-low/60',
      bgClass: 'bg-severity-low/5',
      textClass: 'text-severity-low',
      iconBg: 'bg-severity-low/10 text-severity-low border border-severity-low/20',
    },
    {
      label: 'Healthy Queries',
      value: healthyCount.toLocaleString(),
      subtext: 'Compliant with SLA index',
      icon: CheckCircle2,
      borderClass: 'border-severity-healthy/30 hover:border-severity-healthy/60',
      bgClass: 'bg-severity-healthy/5',
      textClass: 'text-severity-healthy',
      iconBg: 'bg-severity-healthy/10 text-severity-healthy border border-severity-healthy/20',
    },
  ];

  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <div
            key={card.label}
            className={`relative overflow-hidden rounded-xl border bg-slate-900/80 p-4 shadow-lg backdrop-blur transition-all duration-200 ${card.borderClass} ${card.bgClass}`}
          >
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                {card.label}
              </span>
              <div className={`flex h-7 w-7 items-center justify-center rounded-lg ${card.iconBg}`}>
                <Icon className="h-3.5 w-3.5" />
              </div>
            </div>

            <div className="mt-3 flex items-baseline gap-2">
              <span className={`text-2xl font-black tracking-tight ${card.textClass}`}>
                {card.value}
              </span>
            </div>

            <p className="mt-1.5 text-[11px] text-slate-400 truncate">
              {card.subtext}
            </p>
          </div>
        );
      })}
    </div>
  );
}
