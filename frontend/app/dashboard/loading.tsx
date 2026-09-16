export default function DashboardLoading() {
  return (
    <div className="space-y-8 animate-pulse">
      {/* Header Skeleton */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-2">
          <div className="h-7 w-48 rounded-lg bg-slate-800" />
          <div className="h-4 w-72 rounded bg-slate-800/60" />
        </div>
        <div className="h-10 w-36 rounded-xl bg-slate-800" />
      </div>

      {/* Main Row: Health Score Gauge Skeleton + Summary Info */}
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Gauge Card Skeleton */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 flex flex-col items-center">
          <div className="w-full flex justify-between border-b border-slate-800/80 pb-4">
            <div className="h-5 w-32 rounded bg-slate-800" />
            <div className="h-5 w-20 rounded bg-slate-800" />
          </div>
          <div className="my-8 h-44 w-44 rounded-full border-8 border-slate-800 flex items-center justify-center">
            <div className="h-10 w-16 rounded bg-slate-800" />
          </div>
          <div className="h-6 w-40 rounded-full bg-slate-800" />
        </div>

        {/* Project Telemetry Card Skeleton */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 lg:col-span-2 space-y-4">
          <div className="h-5 w-44 rounded bg-slate-800" />
          <div className="grid grid-cols-3 gap-4 pt-4">
            <div className="h-20 rounded-xl bg-slate-800/40" />
            <div className="h-20 rounded-xl bg-slate-800/40" />
            <div className="h-20 rounded-xl bg-slate-800/40" />
          </div>
          <div className="h-12 rounded-xl bg-slate-800/40" />
        </div>
      </div>

      {/* 5 Stat Cards Skeleton */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {[1, 2, 3, 4, 5].map((i) => (
          <div
            key={i}
            className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3"
          >
            <div className="flex justify-between">
              <div className="h-3 w-20 rounded bg-slate-800" />
              <div className="h-6 w-6 rounded-lg bg-slate-800" />
            </div>
            <div className="h-8 w-16 rounded bg-slate-800" />
            <div className="h-3 w-28 rounded bg-slate-800/60" />
          </div>
        ))}
      </div>

      {/* Recent Findings Skeleton */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-4">
        <div className="flex justify-between border-b border-slate-800/80 pb-4">
          <div className="h-5 w-48 rounded bg-slate-800" />
          <div className="h-8 w-24 rounded-lg bg-slate-800" />
        </div>
        {[1, 2, 3].map((i) => (
          <div key={i} className="py-3 space-y-2">
            <div className="flex gap-2">
              <div className="h-4 w-12 rounded bg-slate-800" />
              <div className="h-4 w-48 rounded bg-slate-800" />
            </div>
            <div className="h-3 w-3/4 rounded bg-slate-800/60" />
          </div>
        ))}
      </div>
    </div>
  );
}
