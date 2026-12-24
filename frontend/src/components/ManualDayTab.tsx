import React, { useMemo, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Columns,
  Copy,
  Download,
  Eraser,
  Filter,
  Lock,
  Search,
  Sparkles,
  Star,
  X,
} from 'lucide-react';
import {
  ColumnSchemaItem,
  DropdownMeta,
  KalshiScalingMode,
  ManualDayResponse,
  ManualFilterInput,
  RowSummary,
  TimeframeMode,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import { ColumnHeaderFilterBtn, ExcelAutoFilterPopover } from './ExcelAutoFilterPopover';
import { KalshiTargetLadderPanel } from './KalshiTargetLadderPanel';
import { ElementCell, ResultBadge, formatPrice } from './TableBadges';

interface Props {
  profileId: string;
  timeframe?: TimeframeMode;
  onSwitchTimeframe?: (next: TimeframeMode, targetDate?: string) => void;
  allColumns: ColumnSchemaItem[];
  targetDate: string;
  onChangeTargetDate: (date: string) => void;
  dayFilter: string;
  onChangeDayFilter: (day: string) => void;
  includeToday: boolean;
  dateSearch: string;
  onChangeDateSearch: (q: string) => void;
  filters: ManualFilterInput[];
  onChangeFilters: (next: ManualFilterInput[]) => void;
  extraCols: string[];
  onChangeExtraCols: (cols: string[]) => void;
  fullColumns: boolean;
  onSetFullColumns: (full: boolean) => void;
  page: number;
  onChangePage: (p: number) => void;
  data: ManualDayResponse | null;
  onCopyPriorityChainToManual: () => void;
  onDownloadXlsx: () => void;
  isDownloading: boolean;
  onNotify: (msg: string) => void;
  customBasePrice?: number | null;
  onChangeCustomBasePrice?: (next: number | null) => void;
  scalingMode?: KalshiScalingMode;
  onChangeScalingMode?: (mode: KalshiScalingMode) => void;
  strikeStep?: number;
  onChangeStrikeStep?: (step: number) => void;
}

const CORE_9_KEYS = [
  'ELE-PRIM-1',
  'ELE-PRIM-2',
  'ELE-PRIM-3',
  'ELE-PRIM-4',
  'ELE-FINAL-1',
  'ELE-FINAL-2',
  'ELE-FINAL-3',
  'ELE-FINAL-4',
  'GEO-FIG',
];

const GROUP_SHORT_LABELS: Record<number, string> = {
  0: 'ستون‌های کلیدی',
  99: 'همه ۹۴ ستون (A..CP)',
  1: 'گروه ۱: عناصر و رمل (A..S)',
  2: 'گروه ۲: تقویم و حاکمان (T..AB)',
  3: 'گروه ۳: امتیاز عناصر و قطبیت (AC..AQ)',
  4: 'گروه ۴: کانال‌های BCD و اسپرد (AR..AZ)',
  5: 'گروه ۵: برهم‌کنش و زوایا (BA..BQ)',
  6: 'گروه ۶: سیارات سریع/بیرونی (BR..CI)',
  7: 'گروه ۷: قیمت و تسویه (CJ..CP)',
};

export const ManualDayTab: React.FC<Props> = ({
  profileId,
  timeframe = 'daily',
  onSwitchTimeframe,
  allColumns,
  targetDate,
  onChangeTargetDate,
  dayFilter,
  onChangeDayFilter,
  includeToday,
  dateSearch,
  onChangeDateSearch,
  filters,
  onChangeFilters,
  extraCols,
  onChangeExtraCols,
  fullColumns,
  onSetFullColumns,
  page,
  onChangePage,
  data,
  onCopyPriorityChainToManual,
  onDownloadXlsx,
  isDownloading,
  onNotify,
  customBasePrice = null,
  onChangeCustomBasePrice,
  scalingMode = 'pct',
  onChangeScalingMode,
  strikeStep = 0.25,
  onChangeStrikeStep,
}) => {
  const isWeekly = timeframe === 'weekly';
  const [checkedRows, setCheckedRows] = useState<Record<number, boolean>>({});
  const [colSearch94, setColSearch94] = useState<string>('');
  const [selectedGroupView, setSelectedGroupView] = useState<number>(0); // 0 = compact key cols, 99 = all 94, 1..7 = group
  const [openAutoFilterCol, setOpenAutoFilterCol] = useState<string | null>(null);

  const filterMap = useMemo(() => {
    const m: Record<string, ManualFilterInput> = {};
    for (const f of filters) {
      if (f.enabled) m[f.col_key] = f;
    }
    return m;
  }, [filters]);

  const dropdownByKey = useMemo(() => {
    const m: Record<string, DropdownMeta> = {};
    for (const d of data?.dropdowns || []) {
      m[d.col_key] = d;
    }
    return m;
  }, [data?.dropdowns]);

  const upsertFilter = (colKey: string, nextItem: ManualFilterInput | null) => {
    onChangePage(1);
    const rest = filters.filter((f) => f.col_key !== colKey);
    if (!nextItem) {
      onChangeFilters(rest);
    } else {
      onChangeFilters([...rest, nextItem]);
      if (!CORE_9_KEYS.includes(colKey) && !extraCols.includes(colKey)) {
        onChangeExtraCols([...extraCols, colKey]);
      }
    }
  };

  const handleQuickFillGroup = (group: 'prim' | 'final' | 'ele_p') => {
    if (!data?.target_row) return;
    onChangePage(1);
    const keys =
      group === 'prim'
        ? ['ELE-PRIM-1', 'ELE-PRIM-2', 'ELE-PRIM-3', 'ELE-PRIM-4']
        : group === 'final'
        ? ['ELE-FINAL-1', 'ELE-FINAL-2', 'ELE-FINAL-3', 'ELE-FINAL-4']
        : ['ELE-P-1', 'ELE-P-2', 'ELE-P-3', 'ELE-P-4'];
    const vals =
      group === 'prim'
        ? data.target_row.prim
        : group === 'final'
        ? data.target_row.final
        : data.target_row.ele_p;

    const rest = filters.filter((f) => !keys.includes(f.col_key));
    const added: ManualFilterInput[] = keys
      .map((k, idx) => ({
        col_key: k,
        mode: 'categorical' as const,
        values: vals[idx] ? [vals[idx]] : [],
        tolerance: null,
        enabled: true,
      }))
      .filter((f) => f.values.length > 0);
    onChangeFilters([...rest, ...added]);
    if (group === 'ele_p') {
      const nextExtra = Array.from(new Set([...extraCols, ...keys]));
      onChangeExtraCols(nextExtra);
    }
  };

  const handleApplyNextRecommendation = () => {
    const rec = data?.next_recommendation;
    if (!rec) return;
    upsertFilter(rec.col_key, {
      col_key: rec.col_key,
      mode: 'categorical',
      values: [rec.value],
      enabled: true,
    });
  };

  const handleRemoveExtraColumn = (colKey: string) => {
    onChangeExtraCols(extraCols.filter((k) => k !== colKey));
    upsertFilter(colKey, null);
  };

  const handleSwitchTableGroup = (grpId: number) => {
    setSelectedGroupView(grpId);
    if (grpId !== 0 && !fullColumns) {
      onSetFullColumns(true);
    } else if (grpId === 0 && fullColumns) {
      onSetFullColumns(false);
    }
  };

  const checkedList = useMemo(() => {
    const rows = data?.rows || [];
    return rows.filter((r) => checkedRows[r.row_order]);
  }, [data?.rows, checkedRows]);

  const handleCopyChecked = async () => {
    if (checkedList.length === 0) return;
    const lines = checkedList.map((r) =>
      [
        r.date_raw || r.date,
        r.day,
        formatPrice(r.price),
        r.actual_dir,
        ...r.prim,
        ...r.final,
        r.geo_fig,
      ].join('\t')
    );
    await navigator.clipboard.writeText(lines.join('\n'));
    onNotify(`${checkedList.length} ردیف در کلیپ‌بورد کپی شد.`);
  };

  const stats = data?.stats;
  const targetRow: RowSummary | null = data?.target_row || null;
  const dropdowns = data?.dropdowns || [];
  const coreDropdowns = dropdowns.filter((d) => CORE_9_KEYS.includes(d.col_key));
  const extraDropdowns = dropdowns.filter((d) => !CORE_9_KEYS.includes(d.col_key));

  // Searchable 94-Column Quick AutoFilter Launcher
  const matching94Cols = useMemo(() => {
    const nonBlank = allColumns.filter((c) => c.kind !== 'blank');
    const q = colSearch94.trim().toLowerCase();
    if (!q) return nonBlank;
    return nonBlank.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.excel_letter.toLowerCase().includes(q) ||
        c.persian_label.toLowerCase().includes(q) ||
        c.col_key.toLowerCase().includes(q)
    );
  }, [allColumns, colSearch94]);

  // Visible columns when in 94-column / group mode
  const visibleFullColumns = useMemo(() => {
    if (selectedGroupView === 99) return allColumns;
    if (selectedGroupView >= 1 && selectedGroupView <= 7) {
      return allColumns.filter((c) => c.group_id === selectedGroupView);
    }
    return allColumns;
  }, [allColumns, selectedGroupView]);

  const describeActiveFilter = (f: ManualFilterInput): string => {
    const negPrefix = f.negate ? 'NOT ' : '';
    if (f.lock_target) return `${negPrefix}= ★ TARGET`;
    if (f.tolerance !== undefined && f.tolerance !== null && String(f.tolerance) !== '') {
      return `${negPrefix}TARGET ±${f.tolerance}`;
    }
    if (
      (f.min !== undefined && f.min !== null && String(f.min) !== '') ||
      (f.max !== undefined && f.max !== null && String(f.max) !== '')
    ) {
      return `${negPrefix}[${f.min ?? 'Min'} .. ${f.max ?? 'Max'}]`;
    }
    if (f.values.length === 1) return `${negPrefix}${f.values[0]}`;
    if (f.values.length > 1) {
      const preview = f.values.slice(0, 3).join(' | ');
      const more = f.values.length > 3 ? ` +${f.values.length - 3}` : '';
      return `${negPrefix}[${f.values.length}] ${preview}${more}`;
    }
    return 'ACTIVE';
  };

  const renderDropdownCard = (dd: DropdownMeta, isRemovable: boolean) => {
    const active = filterMap[dd.col_key];
    const isMulti = (active?.values?.length || 0) > 1;
    const singleVal = !isMulti && active?.values?.length === 1 ? active.values[0] : '';
    const isActive = Boolean(active);
    const clampedInfo = data?.applied_filters?.find((af) => af.col_key === dd.col_key)?.clamped_range;

    return (
      <div
        key={dd.col_key}
        className={`flex flex-col gap-1.5 p-2.5 rounded-lg border transition ${
          isActive
            ? 'bg-amber-50/80 border-amber-300 shadow-2xs'
            : 'bg-white border-slate-200 hover:border-slate-300'
        }`}
      >
        {/* Top Row: Column Short Label + ★ Target Value (UP/DN) + Excel AutoFilter Popover Button */}
        <div className="flex items-center justify-between gap-1">
          <div className="min-w-0 flex items-center gap-1 flex-wrap">
            <span
              dir="ltr"
              className={`text-[11px] font-mono font-extrabold ${
                isActive ? 'text-amber-950' : 'text-slate-700'
              }`}
              title={`${dd.excel_letter}:${dd.name} — ${dd.persian_label}`}
            >
              <span className="text-sky-700 mr-0.5">{dd.excel_letter}:</span>
              {dd.short_label.includes(':') ? dd.name : dd.short_label}
            </span>

            {dd.target_value && (
              <button
                type="button"
                onClick={() =>
                  upsertFilter(dd.col_key, {
                    col_key: dd.col_key,
                    mode: 'categorical',
                    values: [dd.target_value],
                    lock_target: true,
                    enabled: true,
                  })
                }
                title="کلیک برای قفل فوری روی مقدار روز هدف ★"
                className="inline-flex items-center gap-1 rounded bg-amber-100 hover:bg-amber-200 border border-amber-300 px-1.5 py-0.2 font-mono text-[10px] font-bold text-amber-950 transition"
                dir="ltr"
              >
                <span>★ {dd.target_value}</span>
                <span className="text-emerald-700">{dd.target_up_count ?? 0}U</span>
                <span className="text-slate-400">/</span>
                <span className="text-rose-700">{dd.target_down_count ?? 0}D</span>
              </button>
            )}
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              data-testid={`open-autofilter-${dd.col_key}`}
              onClick={() => setOpenAutoFilterCol(dd.col_key)}
              className={`h-6 px-1.5 rounded border text-[10px] font-bold flex items-center gap-1 transition ${
                isActive
                  ? 'bg-sky-700 text-white border-sky-700'
                  : 'bg-slate-50 hover:bg-sky-50 text-slate-700 border-slate-300'
              }`}
              title="بازکردن دراپ‌داون کامل Excel AutoFilter (جستجو، تیک چندمقداری با UP/DOWN و بازه عددی اکسل)"
            >
              <Filter className="h-2.5 w-2.5" />
              <span>AutoFilter</span>
            </button>

            {isRemovable && (
              <button
                type="button"
                onClick={() => handleRemoveExtraColumn(dd.col_key)}
                className="p-0.5 rounded hover:bg-rose-100 text-slate-400 hover:text-rose-600"
                title="حذف کارت از پنل سریع"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Bottom Control: Fast Dropdown with UP/DOWN counts per option OR Active Multi/Range Summary Button */}
        {isActive && (isMulti || active?.mode === 'range' || active?.negate) ? (
          <div className="flex items-center justify-between gap-1.5 h-8 rounded border border-amber-400 bg-white px-2 text-xs">
            <button
              type="button"
              onClick={() => setOpenAutoFilterCol(dd.col_key)}
              dir="ltr"
              className="font-mono font-bold text-amber-950 truncate flex-1 text-left"
            >
              {describeActiveFilter(active!)}
              {clampedInfo ? ` [${clampedInfo[0]}..${clampedInfo[1]}]` : ''}
            </button>
            <button
              type="button"
              onClick={() => upsertFilter(dd.col_key, null)}
              className="text-rose-600 hover:text-rose-800 font-extrabold px-1"
              title="پاک‌کردن فیلتر این ستون"
            >
              ×
            </button>
          </div>
        ) : dd.options.length > 0 && (dd.total_distinct ?? dd.options.length) <= 80 ? (
          <select
            dir="ltr"
            value={singleVal}
            onChange={(e) => {
              const val = e.target.value;
              if (!val) {
                upsertFilter(dd.col_key, null);
              } else {
                upsertFilter(dd.col_key, {
                  col_key: dd.col_key,
                  mode: 'categorical',
                  values: [val],
                  tolerance: null,
                  enabled: true,
                });
              }
            }}
            className={`h-8 rounded border text-xs font-mono px-2 focus:outline-none focus:ring-1 focus:ring-sky-600 ${
              singleVal
                ? 'border-amber-400 bg-white text-amber-950 font-bold'
                : 'border-slate-300 bg-white text-slate-800'
            }`}
          >
            <option value="">— همه مقادیر ({dd.options.length}) —</option>
            {dd.options.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.is_target ? '★ ' : ''}
                {opt.value} — UP {opt.up_count} / DN {opt.down_count} ({opt.win_rate_pct}% · N={opt.count})
              </option>
            ))}
          </select>
        ) : (
          <button
            type="button"
            onClick={() => setOpenAutoFilterCol(dd.col_key)}
            className="h-8 rounded border border-slate-300 bg-white hover:bg-slate-50 px-2.5 text-xs text-slate-700 flex items-center justify-between font-mono"
            dir="ltr"
          >
            <span>
              {dd.excel_min !== null && dd.excel_max !== null
                ? `Range [${dd.excel_min} .. ${dd.excel_max}]`
                : `${dd.total_distinct ?? dd.options.length} values`}
            </span>
            <span className="text-[11px] font-sans text-sky-700 font-bold">انتخاب در AutoFilter ▼</span>
          </button>
        )}
      </div>
    );
  };

  return (
    <div className="flex flex-col gap-3">
      {/* Box 1: Collapsible Quick Group AutoFilter Cards & Helper Controls */}
      <CollapsibleBox
        storageKey="tab1_quick_filters"
        defaultExpanded={true}
        bodyClassName="p-3 border-t border-slate-200/80 space-y-2.5 bg-slate-50/40"
        icon={<Filter className="h-4 w-4 text-sky-700" />}
        title="کارت‌های فیلتر سریع گروه‌های ستونی و قیف Excel AutoFilter (۹۴ ستون A..CP)"
        summaryPills={
          stats ? (
            <>
              <span className="px-2 py-0.5 rounded bg-slate-900 text-amber-300 font-mono font-bold ltr-num">
                فیلتر فعال: {filters.filter((f) => f.enabled).length}
              </span>
              <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-mono font-bold ltr-num">
                UP {stats.up_count} / DN {stats.down_count} ({stats.win_rate_pct}%)
              </span>
              <span className="px-2 py-0.5 rounded bg-white text-slate-700 border border-slate-200 font-mono font-bold ltr-num">
                N={stats.total_rows.toLocaleString()}
              </span>
            </>
          ) : null
        }
      >
      {/* 1. Manual Mode Helper Controls Card (SILVER-FILTER-PRIORITY) */}
      <section className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs space-y-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          {/* DAY / WEEK-DAYS Filter */}
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-slate-500 font-medium">
              {isWeekly ? 'نوع هفته:' : 'روز:'}
            </span>
            <select
              id="day-filter-select"
              value={dayFilter}
              onChange={(e) => {
                onChangePage(1);
                onChangeDayFilter(e.target.value);
              }}
              className="h-8 rounded-md border border-slate-300 bg-white px-2 text-xs font-semibold text-slate-800 focus:outline-none focus:ring-1 focus:ring-sky-600"
            >
              {isWeekly ? (
                <>
                  <option value="ALL">همه هفته‌ها (ALL)</option>
                  <option value="TARGET_DAY">
                    ★ هم‌تعداد روز هفته هدف ({targetRow?.days_badge || targetRow?.cells?.Is_Same_Weekday || '5D'})
                  </option>
                  <option value="5D">هفته‌های کامل ۵ روزه (5D)</option>
                  <option value="4D">هفته‌های تعطیل ۴ روزه (4D)</option>
                  <option value="3D">هفته‌های کوتاه ۳ روزه (3D)</option>
                </>
              ) : (
                <>
                  <option value="TARGET_DAY">
                    ★ {data?.target_day_persian || 'روز هدف'} (هدف)
                  </option>
                  <option value="ALL">همه روزهای هفته (ALL)</option>
                  <option value="MONDAY">دوشنبه (Mon)</option>
                  <option value="TUESDAY">سه‌شنبه (Tue)</option>
                  <option value="WEDNESDAY">چهارشنبه (Wed)</option>
                  <option value="THURSDAY">پنجشنبه (Thu)</option>
                  <option value="FRIDAY">جمعه (Fri)</option>
                </>
              )}
            </select>
          </div>

          {/* Date Search Input */}
          <div className="relative min-w-[165px]">
            <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400 pointer-events-none" />
            <input
              id="date-search-input"
              type="text"
              dir="ltr"
              value={dateSearch}
              onChange={(e) => {
                onChangePage(1);
                onChangeDateSearch(e.target.value);
              }}
              placeholder="فیلتر تاریخ (مثلاً 2026-11)"
              className="h-8 w-full rounded-md border border-slate-300 bg-white pl-8 pr-2.5 font-mono text-xs text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-sky-600"
            />
          </div>

          {/* Live UP / DOWN + AVG-UP / AVG-DOWN Strip */}
          {stats && (
            <div
              dir="ltr"
              className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 border border-slate-200 px-3 py-1.5 font-mono text-xs"
            >
              <ResultBadge dir={stats.dominant_dir === 'NEUTRAL' ? 'PENDING' : stats.dominant_dir} />
              <span className="text-emerald-700 font-extrabold">UP {stats.up_count}</span>
              <span className="text-slate-400 text-[11px]">
                (AVG <b className="text-emerald-800">+{stats.avg_up.toFixed(2)}</b>)
              </span>
              <span className="text-slate-300">|</span>
              <span className="text-rose-600 font-extrabold">DOWN {stats.down_count}</span>
              <span className="text-slate-400 text-[11px]">
                (AVG <b className="text-rose-700">{stats.avg_down.toFixed(2)}</b>)
              </span>
              <span className="text-slate-300">|</span>
              <span className="text-slate-800 font-bold" dir="rtl">
                <b className="font-mono">{stats.total_rows.toLocaleString()}</b> از{' '}
                <span className="font-mono text-slate-500">
                  {(data?.base_pool_rows ?? 0).toLocaleString()}
                </span>{' '}
                ردیف
              </span>
              {stats.total_rows > 0 && (
                <span
                  className={`px-1.5 py-0.5 rounded text-[10px] font-extrabold ${
                    stats.dominant_dir === 'UP'
                      ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                      : stats.dominant_dir === 'DOWN'
                      ? 'bg-rose-100 text-rose-800 border border-rose-300'
                      : 'bg-slate-200 text-slate-700'
                  }`}
                >
                  {stats.win_rate_pct}%
                </span>
              )}
            </div>
          )}
        </div>

        {/* One-Click Narrowing Helper Buttons (matching FormulaPriorityTab) */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
          <div className="flex flex-wrap items-center gap-1.5">
            {data?.next_recommendation && (
              <button
                id="btn-apply-next-largest"
                type="button"
                onClick={handleApplyNextRecommendation}
                className="h-7 px-2.5 rounded-md bg-amber-500 hover:bg-amber-600 text-slate-950 text-[11px] font-extrabold flex items-center gap-1 shadow-2xs"
                title="اعمال خودکار ستونی که بیشترین تکرار همزاد را با روز هدف در استخر فعلی دارد"
              >
                <Sparkles className="h-3 w-3" />
                <span>انتخاب بعدی بیشترین تکرار ★</span>
                <span dir="ltr" className="font-mono">
                  {data.next_recommendation.short_label}={data.next_recommendation.value} (
                  {data.next_recommendation.up_count}U/{data.next_recommendation.down_count}D · N=
                  {data.next_recommendation.count})
                </span>
              </button>
            )}

            <button
              id="btn-apply-priority-chain-to-manual"
              type="button"
              onClick={onCopyPriorityChainToManual}
              className="h-7 px-2.5 rounded-md border border-sky-300 bg-sky-50 hover:bg-sky-100 text-sky-900 text-[11px] font-bold"
            >
              ⚡ اعمال پله‌های فرمول اولویت فعال
            </button>

            <button
              id="quick-fill-prim-btn"
              type="button"
              onClick={() => handleQuickFillGroup('prim')}
              className="h-7 px-2.5 rounded-md border border-amber-300 bg-white hover:bg-amber-50 text-amber-800 text-[11px] font-mono font-bold"
            >
              PRIM هدف ★
            </button>

            <button
              id="quick-fill-final-btn"
              type="button"
              onClick={() => handleQuickFillGroup('final')}
              className="h-7 px-2.5 rounded-md border border-sky-300 bg-white hover:bg-sky-50 text-sky-800 text-[11px] font-mono font-bold"
            >
              FINAL هدف ★
            </button>

            <button
              id="quick-fill-elep-btn"
              type="button"
              onClick={() => handleQuickFillGroup('ele_p')}
              className="h-7 px-2.5 rounded-md border border-teal-300 bg-white hover:bg-teal-50 text-teal-800 text-[11px] font-mono font-bold"
            >
              ELE-P هدف ★
            </button>
          </div>

          <div className="flex items-center gap-2">
            {filters.length > 0 && (
              <button
                id="clear-manual-filters-btn"
                type="button"
                onClick={() => {
                  onChangePage(1);
                  onChangeFilters([]);
                }}
                className="h-7 px-2.5 rounded-md border border-rose-300 bg-rose-50 hover:bg-rose-100 text-rose-700 text-[11px] font-extrabold flex items-center gap-1"
              >
                <Eraser className="h-3 w-3" />
                <span>پاک‌کردن فیلترها ({filters.length})</span>
              </button>
            )}

            <button
              id="export-xlsx-manual-btn"
              type="button"
              onClick={onDownloadXlsx}
              disabled={isDownloading}
              className="h-7 px-2.5 rounded-md border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-900 text-[11px] font-bold flex items-center gap-1 disabled:opacity-50"
            >
              <Download className="h-3 w-3" />
              <span>{isDownloading ? '...' : 'دانلود اکسل (.xlsx)'}</span>
            </button>
          </div>
        </div>

        {/* Active Progressive Filter Funnel Chips */}
        {(data?.applied_filters?.length || 0) > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-100">
            <span className="text-[11px] font-bold text-slate-500">قیف فیلترهای فعال اکسل:</span>
            {data!.applied_filters.map((af, idx) => {
              const rawF = filterMap[af.col_key];
              return (
                <span
                  key={`${af.col_key}-${idx}`}
                  dir="ltr"
                  className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 text-amber-300 px-2 py-0.5 font-mono text-[11px] font-bold"
                >
                  <button
                    type="button"
                    onClick={() => setOpenAutoFilterCol(af.col_key)}
                    className="hover:underline flex items-center gap-1"
                    title="کلیک برای ویرایش فیلتر این ستون"
                  >
                    {af.lock_target && <Lock className="h-2.5 w-2.5 text-amber-400" />}
                    <span>
                      {af.excel_letter}:{af.name} = {rawF ? describeActiveFilter(rawF) : ''}
                    </span>
                    <span className="text-[10px] text-emerald-300">
                      ({af.after_up ?? 0}U/{af.after_down ?? 0}D)
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => upsertFilter(af.col_key, null)}
                    className="text-rose-300 hover:text-white font-extrabold"
                    title="حذف فیلتر"
                  >
                    ×
                  </button>
                </span>
              );
            })}
          </div>
        )}
      </section>

      {/* 2. Core 3x3 Faceted AutoFilter Cards + Universal 94-Column Excel AutoFilter Picker */}
      <section className="rounded-xl border border-slate-200 bg-slate-50/85 p-3 shadow-2xs space-y-2.5">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {coreDropdowns.map((dd) => renderDropdownCard(dd, false))}
          {extraDropdowns.map((dd) => renderDropdownCard(dd, true))}
        </div>

        {/* Universal 94-Column AutoFilter Launcher Bar */}
        <div className="pt-2.5 border-t border-slate-200/80 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-extrabold text-slate-800 flex items-center gap-1">
              <Filter className="h-3.5 w-3.5 text-sky-700" />
              <span>فیلتر مستقیم Excel AutoFilter روی هر ۹۴ ستون (A تا CP):</span>
            </span>

            <input
              id="search-94col-input"
              type="text"
              value={colSearch94}
              onChange={(e) => setColSearch94(e.target.value)}
              placeholder="جستجوی نام یا حرف ستون (مثلاً BCD، AX، Spread)..."
              className="h-7 w-52 rounded border border-slate-300 bg-white px-2 text-xs text-slate-800 focus:outline-none focus:ring-1 focus:ring-sky-600"
            />

            <select
              id="open-94col-autofilter-select"
              value=""
              onChange={(e) => {
                const ck = e.target.value;
                if (!ck) return;
                if (!CORE_9_KEYS.includes(ck) && !extraCols.includes(ck)) {
                  onChangeExtraCols([...extraCols, ck]);
                }
                setOpenAutoFilterCol(ck);
              }}
              className="h-7 rounded border border-sky-300 bg-white px-2 text-xs font-semibold text-slate-800 focus:outline-none focus:ring-1 focus:ring-sky-600 max-w-xs"
            >
              <option value="">
                — انتخاب ستون برای بازکردن AutoFilter ({matching94Cols.length} ستون) —
              </option>
              {matching94Cols.map((c) => {
                const tVal = targetRow?.cells?.[c.col_key] ?? '';
                return (
                  <option key={c.col_key} value={c.col_key}>
                    {c.excel_letter} · {c.name} — {c.persian_label}
                    {tVal ? ` (★ ${tVal})` : ''}
                  </option>
                );
              })}
            </select>
          </div>

          {/* Table Column Group View Switcher (Compact vs All 94 Cols vs Group 1..7) */}
          <div className="flex flex-wrap items-center gap-1.5">
            <Columns className="h-3.5 w-3.5 text-slate-500" />
            <select
              id="table-column-group-select"
              value={selectedGroupView}
              onChange={(e) => handleSwitchTableGroup(Number(e.target.value))}
              className="h-7 rounded border border-slate-300 bg-white px-2 text-xs font-bold text-slate-800 focus:outline-none focus:ring-1 focus:ring-sky-600"
            >
              {[0, 99, 1, 2, 3, 4, 5, 6, 7].map((gid) => (
                <option key={gid} value={gid}>
                  نمایش جدول: {GROUP_SHORT_LABELS[gid]}
                </option>
              ))}
            </select>
          </div>
        </div>
      </section>
      </CollapsibleBox>

      {/* 2b. Collapsible Leak-Free (Date < Target) Kalshi Barbell Targets & Strike Fair-Value Panel for Current AutoFilter */}
      <KalshiTargetLadderPanel
        kalshi={data?.kalshi_targets}
        profileId={profileId}
        timeframe={timeframe}
        onSwitchTimeframe={onSwitchTimeframe}
        sourceMode="manual"
        manualFilters={filters}
        dayFilter={dayFilter}
        customBasePrice={customBasePrice}
        onChangeCustomBasePrice={onChangeCustomBasePrice}
        scalingMode={scalingMode}
        onChangeScalingMode={onChangeScalingMode}
        strikeStep={strikeStep}
        onChangeStrikeStep={onChangeStrikeStep}
        collapsible
        defaultExpanded={false}
        storageKeyPrefix="tab1_kalshi"
        titlePrefix="فیلتر دستی AutoFilter"
        onSelectRefDate={onChangeTargetDate}
        onNotify={onNotify}
      />

      {/* 3. Main Excel Data Table with AutoFilter Buttons on EVERY Column Header & Pinned TARGET ★ Row */}
      <CollapsibleBox
        storageKey="tab1_excel_table"
        defaultExpanded={true}
        bodyClassName="p-0 border-t border-slate-200"
        icon={<Columns className="h-4 w-4 text-emerald-700" />}
        title={`جدول ردیف‌های فیلترشده اکسل و ردیف هدف ★ (${GROUP_SHORT_LABELS[selectedGroupView]})`}
        summaryPills={
          stats ? (
            <>
              <span className="px-2 py-0.5 rounded bg-slate-900 text-amber-300 font-mono font-bold ltr-num">
                {stats.total_rows.toLocaleString()} ردیف
              </span>
              <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-mono font-bold ltr-num">
                {stats.up_count}U / {stats.down_count}D ({stats.win_rate_pct}%)
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 font-mono ltr-num">
                صفحه {data?.pagination.page ?? 1}/{data?.pagination.total_pages ?? 1}
              </span>
            </>
          ) : null
        }
      >
      <div className="overflow-x-auto bg-white">
        {selectedGroupView === 0 ? (
          <table className="w-full text-right text-xs border-collapse" dir="rtl">
            <thead className="sticky top-0 z-10 bg-slate-100 border-b border-slate-200 text-slate-600 font-mono text-[10px] font-bold uppercase">
              <tr>
                <th className="px-2 py-2 w-8 text-center" />
                <th className="px-2 py-2 w-14 text-center">#</th>
                <th className="px-2 py-2 text-right">
                  <ColumnHeaderFilterBtn
                    label="DATE"
                    excelLetter="U"
                    colKey="Date"
                    activeFilter={filterMap['Date']}
                    onOpen={setOpenAutoFilterCol}
                    align="right"
                  />
                </th>
                <th className="px-2 py-2 text-right">
                  <ColumnHeaderFilterBtn
                    label={isWeekly ? 'DAYS' : 'DAY'}
                    excelLetter={isWeekly ? 'W' : 'A'}
                    colKey={isWeekly ? 'Is_Same_Weekday' : 'DAY'}
                    activeFilter={filterMap[isWeekly ? 'Is_Same_Weekday' : 'DAY']}
                    onOpen={setOpenAutoFilterCol}
                    align="right"
                  />
                </th>
                <th className="px-2 py-2 text-right">
                  <ColumnHeaderFilterBtn
                    label="PRICE"
                    excelLetter="CL"
                    colKey="Close_Price"
                    activeFilter={filterMap['Close_Price']}
                    onOpen={setOpenAutoFilterCol}
                    align="right"
                  />
                </th>
                <th className="px-2 py-2 text-center">
                  <ColumnHeaderFilterBtn
                    label="RESULT"
                    excelLetter="CO"
                    colKey="Actual_Dir"
                    activeFilter={filterMap['Actual_Dir']}
                    onOpen={setOpenAutoFilterCol}
                    />
                </th>
                {[1, 2, 3, 4].map((idx) => (
                  <th key={`hp-${idx}`} className="px-1.5 py-2 text-center">
                    <ColumnHeaderFilterBtn
                      label={`PRIM-${idx}`}
                      colKey={`ELE-PRIM-${idx}`}
                      activeFilter={filterMap[`ELE-PRIM-${idx}`]}
                      onOpen={setOpenAutoFilterCol}
                    />
                  </th>
                ))}
                {[1, 2, 3, 4].map((idx) => (
                  <th key={`hf-${idx}`} className="px-1.5 py-2 text-center">
                    <ColumnHeaderFilterBtn
                      label={`FINAL-${idx}`}
                      colKey={`ELE-FINAL-${idx}`}
                      activeFilter={filterMap[`ELE-FINAL-${idx}`]}
                      onOpen={setOpenAutoFilterCol}
                    />
                  </th>
                ))}
                <th className="px-2 py-2 text-center">
                  <ColumnHeaderFilterBtn
                    label="GEO-FIG"
                    excelLetter="S"
                    colKey="GEO-FIG"
                    activeFilter={filterMap['GEO-FIG']}
                    onOpen={setOpenAutoFilterCol}
                  />
                </th>
                {extraDropdowns.map((ed) => (
                  <th key={ed.col_key} className="px-2 py-2 text-center">
                    <ColumnHeaderFilterBtn
                      label={ed.name}
                      excelLetter={ed.excel_letter}
                      colKey={ed.col_key}
                      activeFilter={filterMap[ed.col_key]}
                      onOpen={setOpenAutoFilterCol}
                    />
                  </th>
                ))}
                <th className="px-2 py-2 text-center text-emerald-700">AVG-UP</th>
                <th className="px-2 py-2 text-center text-rose-600">AVG-DOWN</th>
              </tr>
            </thead>

            <tbody>
              {/* Pinned Highlighted TARGET ★ Row */}
              {targetRow && (
                <tr className="bg-amber-50/90 border-b-2 border-amber-300">
                  <td className="px-2 py-2 text-center">
                    <Star className="h-3.5 w-3.5 inline fill-amber-400 text-amber-600" />
                  </td>
                  <td className="px-2 py-2 text-center">
                    <span className="inline-block bg-amber-300/90 text-amber-950 font-mono text-[10px] font-extrabold px-1.5 py-0.5 rounded">
                      TARGET ★
                    </span>
                  </td>
                  <td className="px-2.5 py-2 ltr-num text-[12px] font-bold text-slate-900 whitespace-nowrap">
                    {isWeekly ? targetRow.date : targetRow.date_raw || targetRow.date}
                  </td>
                  <td className="px-2.5 py-2 ltr-num text-[11px] font-semibold text-slate-700 whitespace-nowrap">
                    {targetRow.day}
                    {isWeekly && (targetRow.days_badge || targetRow.cells?.Is_Same_Weekday) ? (
                      <span className="ml-1 px-1 py-0.2 rounded bg-indigo-100 border border-indigo-300 text-indigo-900 text-[10px] font-extrabold">
                        {targetRow.days_badge || targetRow.cells?.Is_Same_Weekday}
                      </span>
                    ) : null}
                  </td>
                  <td className="px-2.5 py-2 ltr-num text-[12px] font-semibold text-slate-800 whitespace-nowrap">
                    {formatPrice(targetRow.price ?? targetRow.open_price)}
                  </td>
                  <td className="px-2.5 py-2 text-center">
                    <ResultBadge dir={targetRow.actual_dir} />
                  </td>
                  {targetRow.prim.map((v, idx) => (
                    <td key={`tp-${idx}`} className="px-2 py-2 text-center">
                      <ElementCell
                        value={v}
                        highlight={Boolean(filterMap[`ELE-PRIM-${idx + 1}`])}
                      />
                    </td>
                  ))}
                  {targetRow.final.map((v, idx) => (
                    <td key={`tf-${idx}`} className="px-2 py-2 text-center">
                      <ElementCell
                        value={v}
                        highlight={Boolean(filterMap[`ELE-FINAL-${idx + 1}`])}
                      />
                    </td>
                  ))}
                  <td className="px-2.5 py-2 text-center ltr-num text-[12px] font-extrabold tracking-widest text-violet-700">
                    {targetRow.geo_fig || '—'}
                  </td>
                  {extraDropdowns.map((ed) => (
                    <td
                      key={`te-${ed.col_key}`}
                      className="px-2.5 py-2 text-center ltr-num text-[11px] font-bold text-sky-900"
                    >
                      {targetRow.cells[ed.col_key] || '—'}
                    </td>
                  ))}
                  <td className="px-2.5 py-2 text-center ltr-num text-[12px] font-bold text-emerald-700">
                    {stats
                      ? stats.avg_up >= 0
                        ? `+${stats.avg_up.toFixed(2)}`
                        : stats.avg_up.toFixed(2)
                      : '—'}
                  </td>
                  <td className="px-2.5 py-2 text-center ltr-num text-[12px] font-bold text-rose-600">
                    {stats ? stats.avg_down.toFixed(2) : '—'}
                  </td>
                </tr>
              )}

              {/* Historical Filtered Rows */}
              {(data?.rows || []).length === 0 ? (
                <tr>
                  <td
                    colSpan={17 + extraDropdowns.length}
                    className="py-8 text-center text-slate-400 text-xs"
                  >
                    هیچ ردیفی با ترکیب فیلترهای فعلی یافت نشد.
                  </td>
                </tr>
              ) : (
                (data?.rows || []).map((row) => {
                  const isChecked = Boolean(checkedRows[row.row_order]);
                  return (
                    <tr
                      key={row.row_order}
                      className="border-b border-slate-100 hover:bg-sky-50/40 transition-colors"
                    >
                      <td className="px-2 py-2 text-center">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() =>
                            setCheckedRows((prev) => ({
                              ...prev,
                              [row.row_order]: !prev[row.row_order],
                            }))
                          }
                          className="h-3.5 w-3.5 rounded border-slate-300 accent-sky-700 cursor-pointer"
                        />
                      </td>
                      <td className="px-2 py-2 text-center text-slate-400 text-[11px] ltr-num">
                        {row.row_order}
                      </td>
                      <td className="px-2.5 py-2 ltr-num text-[12px] whitespace-nowrap text-slate-800 font-semibold">
                        <button
                          type="button"
                          onClick={() => onChangeTargetDate(row.date)}
                          className="hover:text-sky-700 hover:underline"
                          title="کلیک برای انتخاب به عنوان هدف ★"
                        >
                          {isWeekly ? row.date : row.date_raw || row.date}
                        </button>
                      </td>
                      <td className="px-2.5 py-2 ltr-num text-[11px] text-slate-500 whitespace-nowrap">
                        {row.day}
                        {isWeekly && (row.days_badge || row.cells?.Is_Same_Weekday) ? (
                          <span className="ml-1 px-1 py-0.2 rounded bg-indigo-50 border border-indigo-200 text-indigo-800 text-[10px] font-extrabold">
                            {row.days_badge || row.cells?.Is_Same_Weekday}
                          </span>
                        ) : null}
                      </td>
                      <td className="px-2.5 py-2 ltr-num text-[12px] text-slate-700 whitespace-nowrap">
                        {formatPrice(row.price)}
                      </td>
                      <td className="px-2.5 py-2 text-center">
                        <ResultBadge dir={row.actual_dir} />
                      </td>
                      {row.prim.map((v, idx) => (
                        <td key={`rp-${idx}`} className="px-2 py-2 text-center">
                          <ElementCell value={v} />
                        </td>
                      ))}
                      {row.final.map((v, idx) => (
                        <td key={`rf-${idx}`} className="px-2 py-2 text-center">
                          <ElementCell value={v} />
                        </td>
                      ))}
                      <td className="px-2.5 py-2 text-center ltr-num text-[12px] font-bold tracking-widest text-violet-700">
                        {row.geo_fig || '—'}
                      </td>
                      {extraDropdowns.map((ed) => (
                        <td
                          key={`re-${ed.col_key}`}
                          className="px-2.5 py-2 text-center ltr-num text-[11px] text-slate-700"
                        >
                          {row.cells[ed.col_key] || '—'}
                        </td>
                      ))}
                      <td className="px-2.5 py-2 text-center text-emerald-700 text-[11px] ltr-num font-semibold">
                        {row.actual_dir === 'UP' && row.price_change !== null
                          ? `+${row.price_change.toFixed(2)}`
                          : ''}
                      </td>
                      <td className="px-2.5 py-2 text-center text-rose-600 text-[11px] ltr-num font-semibold">
                        {row.actual_dir === 'DOWN' && row.price_change !== null
                          ? row.price_change.toFixed(2)
                          : ''}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        ) : (
          /* Full 94-Column (A..CP) or Group 1..7 Excel Sheet View — Every Header Has Clickable Excel AutoFilter! */
          <table className="w-full text-right text-xs border-collapse" dir="rtl">
            <thead className="sticky top-0 z-10 bg-slate-100 border-b border-slate-200 text-slate-600 font-mono text-[10px] font-semibold">
              <tr>
                <th className="px-2 py-2 text-center border-l border-slate-200">#</th>
                {visibleFullColumns.map((col) => (
                  <th
                    key={col.col_key}
                    className="px-2 py-2 whitespace-nowrap border-l border-slate-200"
                  >
                    {col.kind === 'blank' ? (
                      <span className="text-slate-300">{col.excel_letter}</span>
                    ) : (
                      <ColumnHeaderFilterBtn
                        label={col.name}
                        excelLetter={col.excel_letter}
                        colKey={col.col_key}
                        activeFilter={filterMap[col.col_key]}
                        onOpen={setOpenAutoFilterCol}
                      />
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {targetRow && (
                <tr className="bg-amber-50/95 border-b-2 border-amber-300 font-bold">
                  <td className="px-2 py-1.5 text-center border-l border-amber-200">
                    <span className="bg-amber-300 text-amber-950 text-[10px] px-1.5 py-0.5 rounded font-mono">
                      TARGET ★
                    </span>
                  </td>
                  {visibleFullColumns.map((col) => (
                    <td
                      key={`tf94-${col.col_key}`}
                      className={`px-2.5 py-1.5 ltr-num whitespace-nowrap border-l border-amber-100 ${
                        filterMap[col.col_key] ? 'bg-amber-200/60 text-slate-950' : ''
                      }`}
                    >
                      {targetRow.cells[col.col_key] || ''}
                    </td>
                  ))}
                </tr>
              )}
              {(data?.rows || []).map((row) => (
                <tr key={row.row_order} className="hover:bg-sky-50/40">
                  <td className="px-2 py-1.5 text-center ltr-num text-slate-400 border-l border-slate-100">
                    {row.row_order}
                  </td>
                  {visibleFullColumns.map((col) => (
                    <td
                      key={`rf94-${row.row_order}-${col.col_key}`}
                      className={`px-2.5 py-1.5 ltr-num whitespace-nowrap border-l border-slate-100 ${
                        filterMap[col.col_key] ? 'bg-sky-50/60 font-semibold text-slate-900' : 'text-slate-700'
                      }`}
                    >
                      {row.cells[col.col_key] || ''}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* 4. Bottom Pagination & Copy Selected Rows */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500 px-3.5 py-2.5 border-t border-slate-200 bg-slate-50/70">
        <div className="flex items-center gap-2">
          <span className="ltr-num">
            {data?.pagination.from_row ?? 0}–{data?.pagination.to_row ?? 0}
          </span>
          <span>از</span>
          <span className="ltr-num font-bold text-slate-700">
            {(data?.pagination.total_rows ?? 0).toLocaleString()}
          </span>
          <span>{isWeekly ? 'هفته تسویه‌شده اکسل' : 'ردیف تسویه‌شده اکسل'}</span>
          <span className="text-[11px] text-slate-400 ltr-num">({data?.query_ms ?? 0} ms)</span>

          {checkedList.length > 0 && (
            <button
              type="button"
              onClick={handleCopyChecked}
              className="h-7 px-2.5 rounded border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 flex items-center gap-1 font-medium mr-2"
            >
              <Copy className="h-3 w-3" />
              <span>کپی انتخابی ({checkedList.length})</span>
            </button>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => onChangePage(page - 1)}
            className="h-7 px-2.5 rounded border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 disabled:opacity-40 flex items-center gap-1"
          >
            <ChevronRight className="h-3.5 w-3.5" />
            <span>قبلی</span>
          </button>
          <span className="px-2 ltr-num font-semibold text-slate-700">
            {data?.pagination.page ?? 1} / {data?.pagination.total_pages ?? 1}
          </span>
          <button
            type="button"
            disabled={!data || page >= data.pagination.total_pages}
            onClick={() => onChangePage(page + 1)}
            className="h-7 px-2.5 rounded border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 disabled:opacity-40 flex items-center gap-1"
          >
            <span>بعدی</span>
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
      </CollapsibleBox>

      {/* Universal 94-Column Excel AutoFilter Modal Popover */}
      <ExcelAutoFilterPopover
        isOpen={Boolean(openAutoFilterCol)}
        colKey={openAutoFilterCol}
        profileId={profileId}
        timeframe={timeframe}
        targetDate={targetDate}
        dayFilter={dayFilter}
        includeToday={includeToday}
        allFilters={filters}
        initialFacet={openAutoFilterCol ? dropdownByKey[openAutoFilterCol] || null : null}
        onApplyFilter={(ck, nextF) => upsertFilter(ck, nextF)}
        onClose={() => setOpenAutoFilterCol(null)}
      />
    </div>
  );
};
