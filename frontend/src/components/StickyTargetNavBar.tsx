import React, { useEffect, useMemo, useState } from 'react';
import { CalendarCheck2, FastForward, RotateCcw, Search, Star, Target } from 'lucide-react';
import { AutoRunResponse, DatasetAudit, KalshiScalingMode, TimeframeMode } from '../types';
import { recomputeKalshiEmpiricalView } from '../utils/kalshiEngine';
import { FormulaConsensusBadge } from './FormulaConsensusBadge';
import { formatPrice } from './TableBadges';

interface Props {
  timeframe?: TimeframeMode;
  audit: DatasetAudit | null;
  targetDate: string;
  onChangeTargetDate: (nextDate: string) => void;
  liveAuto: AutoRunResponse | null;
  activeChainId?: string | null;
  onSelectChainId?: (chainId: string) => void;
  customBasePrice?: number | null;
  onChangeCustomBasePrice?: (next: number | null) => void;
  scalingMode?: KalshiScalingMode;
  strikeStep?: number;
}

const DAY_FA: Record<string, string> = {
  MONDAY: 'دوشنبه (MON)',
  TUESDAY: 'سه‌شنبه (TUE)',
  WEDNESDAY: 'چهارشنبه (WED)',
  THURSDAY: 'پنجشنبه (THU)',
  FRIDAY: 'جمعه (FRI)',
  WEEKLY: 'هفتگی جمع خام (WEEKLY)',
};

export const StickyTargetNavBar: React.FC<Props> = ({
  timeframe = 'daily',
  audit,
  targetDate,
  onChangeTargetDate,
  liveAuto,
  activeChainId,
  onSelectChainId,
  customBasePrice = null,
  onChangeCustomBasePrice,
  scalingMode = 'pct',
  strikeStep = 0.25,
}) => {
  const [jumpQuery, setJumpQuery] = useState<string>('');
  const [p0Text, setP0Text] = useState<string>('');
  const isWeekly = timeframe === 'weekly';

  const dates = useMemo(() => {
    if (isWeekly) {
      return (audit?.weekly_dates || []).map((w) => ({
        date: w.date,
        actual_dir: w.actual_dir,
        weekday: `${w.week_start_date}..${w.week_end_date} (${w.trading_days_count}D)`,
      }));
    }
    return audit?.dates || [];
  }, [isWeekly, audit?.weekly_dates, audit?.dates]);

  const curIdx = dates.findIndex((d) => d.date === targetDate);

  const kalshiView = useMemo(
    () =>
      recomputeKalshiEmpiricalView(liveAuto?.kalshi_targets, {
        customBasePrice,
        scalingMode,
        strikeStep,
      }),
    [liveAuto?.kalshi_targets, customBasePrice, scalingMode, strikeStep]
  );

  useEffect(() => {
    if (kalshiView) {
      setP0Text(kalshiView.base_price.toFixed(2));
    }
  }, [kalshiView?.base_price, targetDate, timeframe]);

  const handleQuickP0Change = (val: string) => {
    setP0Text(val);
    if (!onChangeCustomBasePrice || !kalshiView) return;
    const trimmed = val.trim();
    if (!trimmed) {
      onChangeCustomBasePrice(null);
      return;
    }
    const num = Number(trimmed);
    if (Number.isFinite(num) && num > 0) {
      if (Math.abs(num - kalshiView.default_base_price) < 0.005) {
        onChangeCustomBasePrice(null);
      } else {
        onChangeCustomBasePrice(num);
      }
    }
  };

  const stepBy = (delta: number) => {
    if (!dates.length) return;
    const base = curIdx >= 0 ? curIdx : dates.length - 1;
    const nxt = Math.max(0, Math.min(dates.length - 1, base + delta));
    onChangeTargetDate(dates[nxt].date);
  };

  const matchedJump = React.useMemo(() => {
    const q = jumpQuery.trim().toLowerCase();
    if (!q) return null;
    return (
      dates.find((d) => d.date.toLowerCase().includes(q) || d.weekday.toLowerCase().includes(q)) ||
      null
    );
  }, [jumpQuery, dates]);

  const handleJumpEnter = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && matchedJump) {
      onChangeTargetDate(matchedJump.date);
      setJumpQuery('');
    }
  };

  const tRow = liveAuto?.target_row;
  const dayLabel = tRow?.day ? DAY_FA[tRow.day] || tRow.day : '';
  const bcdVal = tRow?.cells?.BCD_Phase || '';
  const daysBadge = tRow?.days_badge || (isWeekly ? tRow?.cells?.Is_Same_Weekday : '') || '';
  const weekRangeLabel =
    isWeekly && tRow?.week_start_date && tRow?.week_end_date
      ? `${tRow.week_start_date} → ${tRow.week_end_date}`
      : '';

  const lastSettled = isWeekly ? audit?.weekly_last_settled_date : audit?.last_settled_date;
  const firstPending = isWeekly ? audit?.weekly_first_pending_date : audit?.first_pending_date;
  const minDate = (isWeekly ? audit?.weekly_min_date : audit?.min_date) || '2012-01-09';
  const maxDate = (isWeekly ? audit?.weekly_max_date : audit?.max_date) || '2027-02-26';

  return (
    <section
      id="sticky-target-nav-bar"
      data-testid="sticky-target-nav-bar"
      className={`sticky top-1.5 z-30 rounded-xl border text-slate-100 px-3 py-2 shadow-md backdrop-blur-md space-y-1.5 ${
        isWeekly
          ? 'border-indigo-500/70 bg-slate-900/95'
          : 'border-cyan-500/55 bg-slate-900/95'
      }`}
    >
      {/* Row 1: Week/Day Steppers + Last Settled / First Pending + Target Date Picker + Quick Jump */}
      <div className="flex flex-wrap items-center gap-1.5">
        <div className="inline-flex items-center rounded-md border border-slate-700 bg-slate-800/90 p-0.5 gap-0.5">
          <button
            id="btn-step-prev-week"
            type="button"
            onClick={() => stepBy(isWeekly ? -4 : -5)}
            disabled={curIdx <= 0}
            className="h-7 px-2 rounded text-[11px] font-bold text-slate-200 hover:bg-slate-700 hover:text-cyan-300 disabled:opacity-35 whitespace-nowrap"
            title={isWeekly ? '۴ هفته معاملاتی قبل' : '۵ روز معاملاتی قبل (هفته قبل)'}
          >
            {isWeekly ? '⏪ ۴ هفته قبل' : '⏪ هفته قبل'}
          </button>

          <button
            id="btn-step-prev-day"
            type="button"
            onClick={() => stepBy(-1)}
            disabled={curIdx <= 0}
            className="h-7 px-2 rounded text-[11px] font-bold text-slate-100 hover:bg-slate-700 hover:text-cyan-300 border-x border-slate-700/80 disabled:opacity-35 whitespace-nowrap"
          >
            {isWeekly ? '◀ هفته قبل' : '◀ روز قبل'}
          </button>

          <button
            id="btn-step-next-day"
            type="button"
            onClick={() => stepBy(1)}
            disabled={curIdx === -1 || curIdx >= dates.length - 1}
            className="h-7 px-2 rounded text-[11px] font-bold text-slate-100 hover:bg-slate-700 hover:text-cyan-300 border-l border-slate-700/80 disabled:opacity-35 whitespace-nowrap"
          >
            {isWeekly ? 'هفته بعد ▶' : 'روز بعد ▶'}
          </button>

          <button
            id="btn-step-next-week"
            type="button"
            onClick={() => stepBy(isWeekly ? 4 : 5)}
            disabled={curIdx === -1 || curIdx >= dates.length - 1}
            className="h-7 px-2 rounded text-[11px] font-bold text-slate-200 hover:bg-slate-700 hover:text-cyan-300 disabled:opacity-35 whitespace-nowrap"
            title={isWeekly ? '۴ هفته معاملاتی بعد' : '۵ روز معاملاتی بعد (هفته بعد)'}
          >
            {isWeekly ? '۴ هفته بعد ⏩' : 'هفته بعد ⏩'}
          </button>
        </div>

        {/* Last Settled Day / Week */}
        {lastSettled && (
          <button
            id="btn-jump-last-settled"
            type="button"
            onClick={() => onChangeTargetDate(lastSettled)}
            className={`h-7 px-2.5 rounded-md text-[11px] font-bold flex items-center gap-1 border transition-colors whitespace-nowrap ${
              targetDate === lastSettled
                ? 'bg-cyan-400 text-slate-950 border-cyan-300'
                : 'bg-slate-800 hover:bg-slate-700 text-cyan-300 border-cyan-500/50'
            }`}
          >
            <CalendarCheck2 className="h-3.5 w-3.5" />
            <span>{isWeekly ? 'آخرین هفته تسویه' : 'آخرین تسویه'}</span>
            <span dir="ltr" className="font-mono text-[10px] hidden sm:inline">
              {lastSettled}
            </span>
          </button>
        )}

        {/* First Upcoming PENDING Day / Week */}
        {firstPending && (
          <button
            id="btn-jump-first-pending"
            type="button"
            onClick={() => onChangeTargetDate(firstPending)}
            className={`h-7 px-2.5 rounded-md text-[11px] font-bold flex items-center gap-1 border transition-colors whitespace-nowrap ${
              targetDate === firstPending
                ? 'bg-sky-400 text-slate-950 border-sky-300'
                : 'bg-slate-800 hover:bg-slate-700 text-sky-300 border-sky-500/50'
            }`}
          >
            <FastForward className="h-3.5 w-3.5" />
            <span>{isWeekly ? 'هفته جاری PENDING' : 'اولین PENDING'}</span>
            <span dir="ltr" className="font-mono text-[10px] hidden sm:inline">
              {firstPending}
            </span>
          </button>
        )}

        {/* Exact Target Date Input */}
        <div className="flex items-center gap-1">
          <span className="text-[11px] font-bold text-cyan-300 flex items-center gap-0.5">
            <Star className="h-3 w-3 fill-cyan-400 text-cyan-400" />
            <span>{isWeekly ? 'جمعه هدف:' : 'هدف:'}</span>
          </span>
          <input
            id="global-target-date-picker"
            dir="ltr"
            type="date"
            min={minDate}
            max={maxDate}
            value={targetDate}
            onChange={(e) => e.target.value && onChangeTargetDate(e.target.value)}
            className="h-7 rounded-md border border-cyan-400/70 bg-slate-800 px-2 text-[11px] font-mono font-bold text-cyan-100 focus:outline-none focus:ring-1 focus:ring-cyan-400"
          />
        </div>

        {/* Quick Date Jump Search */}
        <div className="relative w-[160px] sm:w-[185px]">
          <Search className="h-3 w-3 text-cyan-400 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            id="input-target-quick-jump"
            dir="ltr"
            type="text"
            value={jumpQuery}
            onChange={(e) => setJumpQuery(e.target.value)}
            onKeyDown={handleJumpEnter}
            placeholder={isWeekly ? 'پرش هفته (2026-12) ↵' : 'پرش تاریخ (2026-12) ↵'}
            className="h-7 w-full rounded-md border border-slate-600 bg-slate-800/90 pl-7 pr-2 text-[11px] font-mono text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-cyan-400"
          />
        </div>

        {matchedJump && (
          <button
            type="button"
            onClick={() => {
              onChangeTargetDate(matchedJump.date);
              setJumpQuery('');
            }}
            className="h-7 px-2 rounded-md bg-cyan-400 hover:bg-cyan-300 text-slate-950 text-[11px] font-mono font-extrabold"
          >
            پرش به {matchedJump.date}
          </button>
        )}
      </div>

      {/* Row 2: Live Target Summary Strip (Signal, Twins U/D, TP2 17:00 Target, Quick P0 Input, Actual Move & Outcome) */}
      {liveAuto && (
        <div
          data-testid="sticky-live-target-badge"
          className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-slate-800 text-[11px] font-mono"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span
              dir="ltr"
              className="inline-flex items-center gap-1 rounded bg-cyan-400/20 border border-cyan-400/40 px-2 py-0.5 font-bold text-cyan-200"
            >
              ★ {liveAuto.target_date}
            </span>

            {weekRangeLabel && (
              <span
                dir="ltr"
                className="rounded bg-indigo-950 border border-indigo-500/50 px-2 py-0.5 font-bold text-indigo-200"
              >
                {weekRangeLabel}
              </span>
            )}

            {daysBadge && (
              <span
                dir="ltr"
                className={`rounded px-1.5 py-0.5 text-[10px] font-extrabold border ${
                  daysBadge === '5D'
                    ? 'bg-emerald-950 border-emerald-500/50 text-emerald-200'
                    : 'bg-cyan-950 border-cyan-500/50 text-cyan-200'
                }`}
              >
                {daysBadge}
              </span>
            )}

            {dayLabel && (
              <span className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 font-sans font-bold text-slate-200">
                {dayLabel}
              </span>
            )}

            {tRow?.geo_fig && (
              <span
                dir="ltr"
                className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-cyan-300 tracking-widest font-bold"
              >
                GEO: {tRow.geo_fig}
              </span>
            )}

            {bcdVal && (
              <span
                dir="ltr"
                className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-sky-300 font-bold"
              >
                BCD: {bcdVal}
              </span>
            )}

            {/* Live Smart Narrowing Signal Pill */}
            <div
              dir="ltr"
              className="inline-flex items-center gap-1.5 rounded bg-slate-800/90 border border-slate-700 px-2.5 py-0.5"
            >
              <span
                className={`rounded px-1.5 py-0.2 text-[10px] font-extrabold ${
                  liveAuto.predicted_dir === 'UP'
                    ? 'bg-emerald-500 text-slate-950'
                    : 'bg-rose-500 text-white'
                }`}
              >
                {liveAuto.predicted_dir}
              </span>
              <span className="font-bold text-slate-100">{liveAuto.win_rate_pct}%</span>
              <span className="text-slate-400">
                ({liveAuto.final_count}: {liveAuto.up_count}U/{liveAuto.down_count}D)
              </span>
            </div>

            {/* Compact Median 17:00 Target (TP2) Badge */}
            {kalshiView?.tp2 && (
              <div
                data-testid="sticky-tp2-badge"
                className="inline-flex items-center gap-1.5 rounded bg-cyan-400/15 border border-cyan-400/45 px-2 py-0.5 text-cyan-200"
              >
                <Target className="h-3 w-3 text-cyan-400 shrink-0" />
                <span className="font-sans font-bold text-[10px] text-cyan-300">
                  {isWeekly ? 'تارگت میانه جمعه ۱۷:۰۰ (TP2):' : 'تارگت میانه ۱۷:۰۰ (TP2):'}
                </span>
                <span dir="ltr" className="font-extrabold text-white tabular-nums">
                  ${formatPrice(kalshiView.tp2.price)}
                </span>
                <span
                  dir="ltr"
                  className={`font-bold tabular-nums text-[10px] ${
                    kalshiView.tp2.pct >= 0 ? 'text-emerald-300' : 'text-rose-300'
                  }`}
                >
                  ({kalshiView.tp2.pct >= 0 ? '+' : ''}
                  {kalshiView.tp2.pct.toFixed(2)}%)
                </span>
                {kalshiView.tp2.hit !== null && (
                  <span
                    className={`text-[10px] font-extrabold ${
                      kalshiView.tp2.hit ? 'text-emerald-300' : 'text-slate-400'
                    }`}
                    title={kalshiView.tp2.hit ? 'TP2 در تسویه ۱۷:۰۰ اصابت کرد' : 'به TP2 نرسید'}
                  >
                    {kalshiView.tp2.hit ? '✓' : '✕'}
                  </span>
                )}
              </div>
            )}

            {/* Quick Base Price 17:00 ($P0) Input Box + Reset to Excel Default */}
            {kalshiView && onChangeCustomBasePrice && (
              <div className="inline-flex items-center gap-1 rounded bg-slate-800/95 border border-slate-600 px-1.5 py-0.5">
                <span className="font-sans text-[10px] font-bold text-slate-300">
                  {isWeekly ? 'Open هفته ($P₀):' : 'پایه ۱۷:۰۰ ($P₀):'}
                </span>
                <input
                  id="sticky-p0-quick-input"
                  data-testid="sticky-p0-quick-input"
                  dir="ltr"
                  type="number"
                  step="0.01"
                  min={0.01}
                  value={p0Text}
                  onChange={(e) => handleQuickP0Change(e.target.value)}
                  className="h-5 w-20 rounded bg-slate-900 border border-slate-600 px-1.5 font-mono text-[11px] font-extrabold text-cyan-200 focus:outline-none focus:border-cyan-400"
                />
                {kalshiView.base_price_source === 'user_override' && (
                  <button
                    type="button"
                    data-testid="sticky-p0-reset-btn"
                    onClick={() => {
                      onChangeCustomBasePrice(null);
                      setP0Text(kalshiView.default_base_price.toFixed(2));
                    }}
                    title={`بازگشت به مقدار پیش‌فرض اکسل ($${formatPrice(kalshiView.default_base_price)})`}
                    className="p-0.5 rounded bg-cyan-400/20 hover:bg-cyan-400/35 text-cyan-200"
                  >
                    <RotateCcw className="h-3 w-3" />
                  </button>
                )}
              </div>
            )}

            {tRow?.price_change !== null && tRow?.price_change !== undefined && (
              <span
                dir="ltr"
                className={`font-bold tabular-nums ${
                  tRow.price_change >= 0 ? 'text-emerald-300' : 'text-rose-300'
                }`}
              >
                Δ {tRow.price_change >= 0 ? '+' : ''}
                {tRow.price_change.toFixed(2)}$
              </span>
            )}

            <span
              data-testid="sticky-live-outcome"
              className={`rounded px-2 py-0.5 text-[10px] font-extrabold ${
                liveAuto.outcome === 'WIN'
                  ? 'bg-emerald-500/25 text-emerald-200 border border-emerald-400/50'
                  : liveAuto.outcome === 'LOSS'
                  ? 'bg-rose-500/25 text-rose-200 border border-rose-400/50'
                  : 'bg-sky-500/25 text-sky-200 border border-sky-400/50'
              }`}
            >
              {liveAuto.outcome === 'PENDING'
                ? isWeekly
                  ? 'PENDING ⏳ (تسویه جمعه ۱۷:۰۰)'
                  : 'PENDING ⏳ (پیش‌رو)'
                : liveAuto.outcome === 'WIN'
                ? `WIN ✓ (${liveAuto.actual_dir})`
                : `LOSS ✗ (${liveAuto.actual_dir})`}
            </span>

            {liveAuto.formula_consensus && (
              <FormulaConsensusBadge
                consensus={liveAuto.formula_consensus}
                activeChainId={activeChainId}
                onSelectChainId={onSelectChainId}
                variant="dark"
              />
            )}
          </div>

          <span className="text-[10px] text-slate-400 font-sans">
            {isWeekly ? 'هفته' : 'ردیف'} #{curIdx >= 0 ? curIdx + 1 : '—'} از{' '}
            {dates.length.toLocaleString()} {isWeekly ? 'هفته' : 'روز معاملاتی'}
          </span>
        </div>
      )}
    </section>
  );
};
