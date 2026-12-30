/* ------------------------------------------------------------------ */
/*  Reusable monochrome charts (Recharts)                              */
/*  All colours come from grayscale CSS tokens so light/dark mode      */
/*  and every chart stay consistent.                                   */
/* ------------------------------------------------------------------ */

import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { BarChart3 } from 'lucide-react'
import { Card, EmptyState } from './ui'
import { compactMoney, money, toNumber } from '../utils/format'

const C = {
  one: 'var(--c-chart-1)',
  two: 'var(--c-chart-2)',
  three: 'var(--c-chart-3)',
  four: 'var(--c-chart-4)',
  five: 'var(--c-chart-5)',
  six: 'var(--c-chart-6)',
  grid: 'var(--c-chart-grid)',
  faint: 'var(--c-faint)',
  muted: 'var(--c-muted)',
  surface: 'var(--c-surface)',
}

export const CHART_PALETTE = [C.one, C.two, C.three, C.four, C.five, C.six]

const axisTick = { fill: C.faint, fontSize: 11, fontFamily: 'Inter, sans-serif' }
const tooltipStyle = {
  background: C.surface,
  border: '1px solid var(--c-line)',
  borderRadius: 10,
  boxShadow: 'var(--sh-pop)',
  color: 'var(--c-ink)',
  fontSize: 12,
  padding: '8px 12px',
}

/* Observe the chart container so charts can reduce margins, ticks and
   height on narrow phones instead of clipping labels or legends. */
function useChartWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const update = () => setWidth(Math.round(el.getBoundingClientRect().width))
    update()
    const observer = new ResizeObserver(update)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return { ref, width }
}

function tick(compact: boolean) {
  return { ...axisTick, fontSize: compact ? 10 : 11 }
}

function TooltipRow({ name, value, color }: { name: string; value: number; color?: string }) {
  return (
    <div className="flex items-center justify-between gap-4 py-0.5 text-xs">
      <span className="flex items-center gap-1.5 text-muted">
        {color && <span className="h-2 w-2 rounded-full" style={{ background: color }} />}
        {name}
      </span>
      <span className="font-semibold text-ink tabular-nums">{money(value)}</span>
    </div>
  )
}

export function MoneyTooltip({
  active,
  payload,
  label,
  labelPrefix = '',
}: {
  active?: boolean
  payload?: Array<{ name?: string; value?: number | string; color?: string; dataKey?: string | number; payload?: Record<string, unknown> }>
  label?: string | number
  labelPrefix?: string
}) {
  if (!active || !payload || payload.length === 0) return null
  return (
    <div style={tooltipStyle}>
      {label !== undefined && (
        <div className="mb-1 text-xs font-semibold text-ink">
          {labelPrefix}
          {String(label)}
        </div>
      )}
      {payload.map((item, i) => (
        <TooltipRow key={i} name={String(item.name || item.dataKey || '')} value={toNumber(item.value)} color={item.color} />
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  Chart card wrapper                                                 */
/* ------------------------------------------------------------------ */
export function ChartCard({
  title,
  subtitle,
  action,
  children,
  className = '',
  empty = false,
  emptyText = 'No data for this period yet.',
  minHeight = 250,
}: {
  title: string
  subtitle?: string
  action?: ReactNode
  children: ReactNode
  className?: string
  empty?: boolean
  emptyText?: string
  minHeight?: number
}) {
  return (
    <Card title={title} subtitle={subtitle} action={action} className={className} padded={false}>
      <div className="p-4 sm:p-5" style={{ minHeight }}>
        {empty ? (
          <EmptyState title="No data to chart" message={emptyText} icon={<BarChart3 className="h-5 w-5" />} className="py-10" />
        ) : (
          children
        )}
      </div>
    </Card>
  )
}

/* ------------------------------------------------------------------ */
/*  Sparkline (summary cards)                                          */
/* ------------------------------------------------------------------ */
export function Sparkline({ values, className = '' }: { values: number[]; className?: string }) {
  if (!values.length) return <div className={className} />
  const W = 120
  const H = 36
  const pad = 3
  const max = Math.max(...values, 1)
  const min = Math.min(...values, 0)
  const span = max - min || 1
  const step = values.length > 1 ? (W - pad * 2) / (values.length - 1) : 0
  const pts = values.map((v, i) => ({
    x: pad + i * step,
    y: pad + (H - pad * 2) * (1 - (v - min) / span),
  }))
  const line = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')
  const area = `${line} L${pts[pts.length - 1].x.toFixed(1)},${H} L${pts[0].x.toFixed(1)},${H} Z`
  const last = pts[pts.length - 1]
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className={`h-full w-full ${className}`} preserveAspectRatio="none" aria-hidden="true">
      <path d={area} fill="var(--c-chart-4)" opacity={0.35} />
      <path d={line} fill="none" stroke="var(--c-chart-1)" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={last.x} cy={last.y} r={2.6} fill="var(--c-chart-1)" stroke="var(--c-surface)" strokeWidth={1.2} />
    </svg>
  )
}

/* ------------------------------------------------------------------ */
/*  1. Grouped Income vs Expenses bar chart (12 months)                */
/* ------------------------------------------------------------------ */
export function IncomeExpenseBarChart({
  data,
  height = 280,
}: {
  data: Array<{ label: string; income: number; expenses: number }>
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 380
  const chartHeight = compact ? Math.min(height, 220) : height
  return (
    <div ref={ref} className="min-w-0 w-full" style={{ height: chartHeight }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: compact ? 18 : 8, left: compact ? 4 : 0, bottom: 0 }} barGap={compact ? 2 : 3}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={C.grid} />
          <XAxis
            dataKey="label"
            tick={tick(compact)}
            tickLine={false}
            axisLine={{ stroke: C.grid }}
            interval="preserveStartEnd"
            minTickGap={compact ? 12 : 6}
          />
          <YAxis
            tick={tick(compact)}
            tickLine={false}
            axisLine={false}
            width={compact ? 42 : 48}
            tickFormatter={(v) => compactMoney(Number(v))}
          />
          <Tooltip content={<MoneyTooltip />} cursor={{ fill: 'var(--c-hover)' }} />
          <Legend iconType="circle" iconSize={compact ? 7 : 8} wrapperStyle={{ fontSize: compact ? 11 : 12, paddingTop: 8 }} />
          <Bar dataKey="income" name="Income" fill={C.one} radius={[4, 4, 0, 0]} maxBarSize={compact ? 14 : 22} />
          <Bar dataKey="expenses" name="Expenses" fill={C.two} radius={[4, 4, 0, 0]} maxBarSize={compact ? 14 : 22} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  2. Three-line trend (Income / Expenses / Balance)                  */
/* ------------------------------------------------------------------ */
export function TrendLineChart({
  data,
  height = 280,
}: {
  data: Array<{ label: string; income: number; expenses: number; balance: number }>
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 380
  const chartHeight = compact ? Math.min(height, 220) : height
  return (
    <div ref={ref} className="min-w-0 w-full" style={{ height: chartHeight }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: compact ? 18 : 12, left: compact ? 4 : 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={C.grid} />
          <XAxis
            dataKey="label"
            tick={tick(compact)}
            tickLine={false}
            axisLine={{ stroke: C.grid }}
            interval="preserveStartEnd"
            minTickGap={compact ? 12 : 8}
          />
          <YAxis
            tick={tick(compact)}
            tickLine={false}
            axisLine={false}
            width={compact ? 42 : 48}
            tickFormatter={(v) => compactMoney(Number(v))}
          />
          <Tooltip content={<MoneyTooltip />} />
          <Legend iconType="plainline" iconSize={compact ? 12 : 16} wrapperStyle={{ fontSize: compact ? 11 : 12, paddingTop: 8 }} />
          <Line type="monotone" dataKey="income" name="Income" stroke={C.one} strokeWidth={2.2} dot={{ r: compact ? 2 : 2.5, fill: C.one }} activeDot={{ r: 4 }} />
          <Line type="monotone" dataKey="expenses" name="Expenses" stroke={C.two} strokeWidth={2.2} dot={{ r: compact ? 2 : 2.5, fill: C.two }} activeDot={{ r: 4 }} />
          <Line type="monotone" dataKey="balance" name="Balance" stroke={C.three} strokeWidth={2} strokeDasharray="5 4" dot={{ r: compact ? 2 : 2.5, fill: C.three }} activeDot={{ r: 4 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  3. Grayscale donut - expense distribution by category              */
/* ------------------------------------------------------------------ */
export interface DonutDatum {
  name: string
  value: number
  color: string
}

export function ExpenseDonutChart({
  data,
  total,
  onSelect,
  height = 230,
}: {
  data: DonutDatum[]
  total: number
  onSelect?: (name: string) => void
  height?: number
}) {
  const { ref, width } = useChartWidth()
  if (data.length === 0) return null
  const compact = width > 0 && width < 320
  const chartHeight = compact ? Math.min(height, 200) : height
  return (
    <div ref={ref} className="min-w-0">
      <div className="relative mx-auto w-full max-w-[280px]" style={{ height: chartHeight }}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Tooltip content={<MoneyTooltip />} />
            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              innerRadius="64%"
              outerRadius="90%"
              paddingAngle={2}
              stroke={C.surface}
              strokeWidth={2}
              onClick={(entry) => {
                const name = (entry as unknown as { name?: string })?.name
                if (name && onSelect) onSelect(name)
              }}
              style={{ cursor: onSelect ? 'pointer' : undefined, outline: 'none' }}
            >
              {data.map((d) => (
                <Cell key={d.name} fill={d.color} />
              ))}
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-4">
          <span className="text-[10px] font-semibold tracking-[0.12em] text-faint uppercase">Total spent</span>
          <span className="mt-0.5 max-w-full text-center text-[13px] leading-tight font-bold tracking-tight break-words text-ink tabular-nums sm:text-[17px]">
            {money(total)}
          </span>
        </div>
      </div>
      <div className="mt-3 space-y-1" role="list" aria-label="Expense categories">
        {data.map((d, i) => (
          <div key={d.name} role="listitem">
            <button
              type="button"
              onClick={() => onSelect?.(d.name)}
              className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg px-2 py-1.5 text-left text-xs transition hover:bg-hover"
              title={`View ${d.name} records`}
              aria-label={`${d.name}: ${money(d.value)}. Open filtered records`}
            >
              <span className="flex min-w-0 items-center gap-2">
                <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: d.color }} />
                <span className="truncate font-medium text-ink">{d.name}</span>
                <span className="text-faint tabular-nums">{Math.round((d.value / Math.max(total, 1)) * 100)}%</span>
              </span>
              <span className="shrink-0 font-semibold text-muted tabular-nums">{money(d.value)}</span>
              <span className="sr-only">{i + 1}</span>
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  4. Daily expense activity                                          */
/* ------------------------------------------------------------------ */
export function DailyActivityChart({
  data,
  height = 240,
}: {
  data: Array<{ day: string; amount: number }>
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 380
  const chartHeight = compact ? Math.min(height, 210) : height
  return (
    <div ref={ref} className="min-w-0 w-full" style={{ height: chartHeight }}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: compact ? 4 : 10, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id="hf-daily-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--c-chart-1)" stopOpacity={0.22} />
              <stop offset="100%" stopColor="var(--c-chart-1)" stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={C.grid} />
          <XAxis dataKey="day" tick={tick(compact)} tickLine={false} axisLine={{ stroke: C.grid }} interval={compact ? 5 : 2} />
          <YAxis
            tick={tick(compact)}
            tickLine={false}
            axisLine={false}
            width={compact ? 42 : 48}
            tickFormatter={(v) => compactMoney(Number(v))}
          />
          <Tooltip content={<MoneyTooltip labelPrefix="Day " />} />
          <Area
            type="monotone"
            dataKey="amount"
            name="Daily expenses"
            stroke={C.one}
            strokeWidth={2}
            fill="url(#hf-daily-fill)"
            activeDot={{ r: 3.5 }}
            dot={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  5. Monthly remaining balance (can be positive or negative)         */
/* ------------------------------------------------------------------ */
export function MonthlyRemainingBarChart({
  data,
  height = 260,
}: {
  data: Array<{ label: string; value: number }>
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 380
  const chartHeight = compact ? Math.min(height, 220) : height
  return (
    <div ref={ref} className="min-w-0 w-full" style={{ height: chartHeight }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: compact ? 18 : 8, left: compact ? 4 : 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={C.grid} />
          <XAxis
            dataKey="label"
            tick={tick(compact)}
            tickLine={false}
            axisLine={{ stroke: C.grid }}
            interval="preserveStartEnd"
            minTickGap={compact ? 12 : 6}
          />
          <YAxis
            tick={tick(compact)}
            tickLine={false}
            axisLine={false}
            width={compact ? 42 : 48}
            tickFormatter={(v) => compactMoney(Number(v))}
          />
          <Tooltip content={<MoneyTooltip />} cursor={{ fill: 'var(--c-hover)' }} />
          <ReferenceLine y={0} stroke={C.faint} strokeWidth={1} />
          <Bar dataKey="value" name="Income − expenses" radius={[4, 4, 0, 0]} maxBarSize={compact ? 16 : 26}>
            {data.map((d, i) => (
              <Cell key={i} fill={d.value >= 0 ? C.one : C.two} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  6. Horizontal Fixed vs Extra expense bar                           */
/* ------------------------------------------------------------------ */
export function FixedVsExtraChart({
  data,
  height = 150,
}: {
  data: Array<{ name: string; value: number }>
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 380
  const chartHeight = compact ? Math.min(height, 200) : height
  const shortLabel = (value: unknown) => {
    const label = String(value)
    if (!compact) return label
    return label
      .replace('Daily / extra expenses', 'Daily / extra')
      .replace('Borrowed repaid', 'Repaid')
      .replace('Lent returns received', 'Returns')
      .replace('Regular income', 'Regular')
      .replace('Extra income', 'Extra')
      .replace('Lent money', 'Lent')
      .replace('Borrowed money', 'Borrowed')
      .replace('Fixed expenses', 'Fixed')
      .replace('Total income', 'Total')
      .replace('Total expenses', 'Total')
  }
  return (
    <div ref={ref} className="min-w-0 w-full" style={{ height: chartHeight }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: compact ? 52 : 64, left: 0, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={C.grid} />
          <XAxis
            type="number"
            tick={tick(compact)}
            tickLine={false}
            axisLine={false}
            tickFormatter={(v) => compactMoney(Number(v))}
          />
          <YAxis
            type="category"
            dataKey="name"
            tick={{ ...axisTick, fill: C.muted, fontSize: compact ? 10 : 11.5 }}
            tickLine={false}
            axisLine={false}
            width={compact ? 68 : 120}
            tickFormatter={compact ? shortLabel : undefined}
          />
          <Tooltip content={<MoneyTooltip />} cursor={{ fill: 'var(--c-hover)' }} />
          <Bar
            dataKey="value"
            name="Amount"
            radius={[0, 4, 4, 0]}
            barSize={compact ? 12 : 18}
            label={{
              position: 'right',
              fill: C.muted,
              fontSize: compact ? 9.5 : 11,
              formatter: (v: unknown) => compactMoney(Number(v)),
            }}
          >
            {data.map((_, i) => (
              <Cell key={i} fill={CHART_PALETTE[i % CHART_PALETTE.length]} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  Admin: registration growth line, status donut, daily bars,         */
/*  verified vs unverified grouped bars.                               */
/* ------------------------------------------------------------------ */
export function RegistrationGrowthChart({
  data,
  height = 250,
}: {
  data: Array<{ label: string; count: number }>
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 380
  const chartHeight = compact ? Math.min(height, 210) : height
  return (
    <div ref={ref} className="min-w-0 w-full" style={{ height: chartHeight }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: compact ? 18 : 12, left: compact ? 4 : 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={C.grid} />
          <XAxis
            dataKey="label"
            tick={tick(compact)}
            tickLine={false}
            axisLine={{ stroke: C.grid }}
            interval="preserveStartEnd"
            minTickGap={compact ? 12 : 8}
          />
          <YAxis allowDecimals={false} tick={tick(compact)} tickLine={false} axisLine={false} width={compact ? 28 : 34} />
          <Tooltip contentStyle={tooltipStyle} cursor={{ stroke: C.grid }} />
          <Line type="monotone" dataKey="count" name="Registrations" stroke={C.one} strokeWidth={2.2} dot={{ r: compact ? 2 : 2.5, fill: C.one }} activeDot={{ r: 4 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

export function StatusDonutChart({
  data,
  total,
  height = 220,
}: {
  data: Array<{ name: string; value: number; color: string }>
  total: number
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 300
  const chartHeight = compact ? Math.min(height, 190) : height
  return (
    <div ref={ref} className="min-w-0">
      <div className="relative mx-auto w-full max-w-[240px]" style={{ height: chartHeight }}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Tooltip contentStyle={tooltipStyle} />
            <Pie data={data} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="88%" paddingAngle={2} stroke={C.surface} strokeWidth={2}>
              {data.map((d) => (
                <Cell key={d.name} fill={d.color} />
              ))}
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-[10px] font-semibold tracking-[0.12em] text-faint uppercase">Users</span>
          <span className="text-xl font-bold text-ink tabular-nums">{total}</span>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap justify-center gap-x-4 gap-y-1.5">
        {data.map((d) => (
          <span key={d.name} className="flex items-center gap-1.5 text-xs text-muted">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: d.color }} />
            {d.name} <span className="font-semibold text-ink tabular-nums">{d.value}</span>
          </span>
        ))}
      </div>
    </div>
  )
}

export function AdminDailyBarChart({
  data,
  height = 250,
}: {
  data: Array<{ label: string; count: number }>
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 380
  const chartHeight = compact ? Math.min(height, 210) : height
  return (
    <div ref={ref} className="min-w-0 w-full" style={{ height: chartHeight }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: compact ? 18 : 8, left: compact ? 4 : 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={C.grid} />
          <XAxis
            dataKey="label"
            tick={tick(compact)}
            tickLine={false}
            axisLine={{ stroke: C.grid }}
            interval="preserveStartEnd"
            minTickGap={compact ? 12 : 8}
          />
          <YAxis allowDecimals={false} tick={tick(compact)} tickLine={false} axisLine={false} width={compact ? 28 : 34} />
          <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'var(--c-hover)' }} />
          <Bar dataKey="count" name="Registrations" fill={C.one} radius={[4, 4, 0, 0]} maxBarSize={compact ? 12 : 18} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

export function VerifiedGroupedBarChart({
  data,
  height = 250,
}: {
  data: Array<{ label: string; verified: number; unverified: number }>
  height?: number
}) {
  const { ref, width } = useChartWidth()
  const compact = width > 0 && width < 380
  const chartHeight = compact ? Math.min(height, 210) : height
  return (
    <div ref={ref} className="min-w-0 w-full" style={{ height: chartHeight }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: compact ? 18 : 8, left: compact ? 4 : 0, bottom: 0 }} barGap={compact ? 2 : 3}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={C.grid} />
          <XAxis
            dataKey="label"
            tick={tick(compact)}
            tickLine={false}
            axisLine={{ stroke: C.grid }}
            interval="preserveStartEnd"
            minTickGap={compact ? 12 : 8}
          />
          <YAxis allowDecimals={false} tick={tick(compact)} tickLine={false} axisLine={false} width={compact ? 28 : 34} />
          <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'var(--c-hover)' }} />
          <Legend iconType="circle" iconSize={compact ? 7 : 8} wrapperStyle={{ fontSize: compact ? 11 : 12, paddingTop: 8 }} />
          <Bar dataKey="verified" name="Verified" fill={C.one} radius={[4, 4, 0, 0]} maxBarSize={compact ? 12 : 18} />
          <Bar dataKey="unverified" name="Unverified" fill={C.two} radius={[4, 4, 0, 0]} maxBarSize={compact ? 12 : 18} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

/* Legacy export kept for older pages: a simple 2-series trend chart. */
export function TrendChart({ data }: { data: Array<{ short_label?: string; month?: string; income: string; expenses: string }> }) {
  return (
    <TrendLineChart
      data={data.map((d) => ({
        label: d.short_label || d.month || '',
        income: toNumber(d.income),
        expenses: toNumber(d.expenses),
        balance: toNumber(d.income) - toNumber(d.expenses),
      }))}
    />
  )
}
