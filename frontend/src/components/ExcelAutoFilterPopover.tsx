import React, { useEffect, useMemo, useState } from 'react';
import { Check, Eraser, Filter, Lock, Search, Star, X } from 'lucide-react';
import { api } from '../api';
import { DropdownMeta, ManualFilterInput, TimeframeMode } from '../types';

interface Props {
  isOpen: boolean;
  colKey: string | null;
  profileId: string;
  timeframe?: TimeframeMode;
  targetDate: string;
  dayFilter: string;
  includeToday: boolean;
  allFilters: ManualFilterInput[];
  initialFacet?: DropdownMeta | null;
  onApplyFilter: (colKey: string, nextFilter: ManualFilterInput | null) => void;
  onClose: () => void;
}

export const ExcelAutoFilterPopover: React.FC<Props> = ({
  isOpen,
  colKey,
  profileId,
  timeframe = 'daily',
  targetDate,
  dayFilter,
  includeToday,
  allFilters,
  initialFacet,
  onApplyFilter,
  onClose,
}) => {
  const [facet, setFacet] = useState<DropdownMeta | null>(initialFacet || null);
  const [contextRows, setContextRows] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(false);
  const [searchText, setSearchText] = useState<string>('');

  // Local draft filter state (like Excel AutoFilter dialog with Apply/Immediate buttons)
  const existing = useMemo(
    () => allFilters.find((f) => f.col_key === colKey && f.enabled) || null,
    [allFilters, colKey]
  );

  const [selectedValues, setSelectedValues] = useState<string[]>([]);
  const [minVal, setMinVal] = useState<string>('');
  const [maxVal, setMaxVal] = useState<string>('');
  const [tolVal, setTolVal] = useState<string>('');
  const [lockTarget, setLockTarget] = useState<boolean>(false);
  const [negate, setNegate] = useState<boolean>(false);

  useEffect(() => {
    if (!isOpen || !colKey) return;
    setSearchText('');
    setSelectedValues(existing?.values ? [...existing.values] : []);
    setMinVal(existing?.min !== undefined && existing?.min !== null ? String(existing.min) : '');
    setMaxVal(existing?.max !== undefined && existing?.max !== null ? String(existing.max) : '');
    setTolVal(
      existing?.tolerance !== undefined && existing?.tolerance !== null
        ? String(existing.tolerance)
        : ''
    );
    setLockTarget(Boolean(existing?.lock_target));
    setNegate(Boolean(existing?.negate));
  }, [isOpen, colKey, existing]);

  useEffect(() => {
    if (!isOpen || !colKey) return;
    let cancelled = false;
    setLoading(true);
    const timer = setTimeout(async () => {
      try {
        const res = await api.getAutoFilterFacet({
          profile_id: profileId,
          timeframe,
          col_key: colKey,
          target_date: targetDate,
          day_filter: dayFilter,
          include_today: includeToday,
          filters: allFilters,
          search: searchText,
          limit: 250,
        });
        if (!cancelled) {
          setFacet(res.facet);
          setContextRows(res.context_pool_rows);
        }
      } catch {
        if (!cancelled && initialFacet) {
          setFacet(initialFacet);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, searchText ? 120 : 0);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [
    isOpen,
    colKey,
    profileId,
    timeframe,
    targetDate,
    dayFilter,
    includeToday,
    allFilters,
    searchText,
    initialFacet,
  ]);

  const options = facet?.options || [];

  // Compute live aggregate UP/DOWN preview of currently checked checkboxes (MUST be called before early return!)
  const checkedPreview = useMemo(() => {
    if (selectedValues.length === 0) return null;
    const setV = new Set(selectedValues);
    let u = 0;
    let d = 0;
    for (const o of options) {
      if (setV.has(o.value)) {
        u += o.up_count;
        d += o.down_count;
      }
    }
    const tot = u + d;
    const wr = tot > 0 ? ((Math.max(u, d) / tot) * 100).toFixed(1) : '0.0';
    return { u, d, tot, wr };
  }, [selectedValues, options]);

  if (!isOpen || !colKey) return null;

  const toggleValue = (v: string) => {
    setLockTarget(false);
    setMinVal('');
    setMaxVal('');
    setTolVal('');
    setSelectedValues((prev) =>
      prev.includes(v) ? prev.filter((x) => x !== v) : [...prev, v]
    );
  };

  const handleLockToTarget = () => {
    if (!facet?.target_value) return;
    onApplyFilter(colKey, {
      col_key: colKey,
      mode: 'categorical',
      values: [facet.target_value],
      lock_target: true,
      tolerance: null,
      min: null,
      max: null,
      negate: false,
      enabled: true,
    });
    onClose();
  };

  const handleQuickTolerance = (tol: number) => {
    onApplyFilter(colKey, {
      col_key: colKey,
      mode: 'range',
      values: [],
      tolerance: tol,
      min: null,
      max: null,
      lock_target: false,
      negate,
      enabled: true,
    });
    onClose();
  };

  const handleConfirmApply = () => {
    if (tolVal.trim() !== '' && facet?.has_numeric) {
      onApplyFilter(colKey, {
        col_key: colKey,
        mode: 'range',
        values: [],
        tolerance: Number(tolVal),
        min: null,
        max: null,
        lock_target: false,
        negate,
        enabled: true,
      });
    } else if ((minVal.trim() !== '' || maxVal.trim() !== '') && facet?.has_numeric) {
      let effMin: number | string | null = minVal.trim() !== '' ? Number(minVal) : null;
      let effMax: number | string | null = maxVal.trim() !== '' ? Number(maxVal) : null;
      if (effMin !== null && facet.excel_min !== null) {
        effMin = Math.max(facet.excel_min, Number(effMin));
      }
      if (effMax !== null && facet.excel_max !== null) {
        effMax = Math.min(facet.excel_max, Number(effMax));
      }
      onApplyFilter(colKey, {
        col_key: colKey,
        mode: 'range',
        values: [],
        min: effMin,
        max: effMax,
        tolerance: null,
        lock_target: false,
        negate,
        enabled: true,
      });
    } else if (lockTarget && facet?.target_value) {
      onApplyFilter(colKey, {
        col_key: colKey,
        mode: 'categorical',
        values: [facet.target_value],
        lock_target: true,
        negate,
        enabled: true,
      });
    } else if (selectedValues.length > 0) {
      onApplyFilter(colKey, {
        col_key: colKey,
        mode: 'categorical',
        values: selectedValues,
        lock_target: false,
        negate,
        enabled: true,
      });
    } else {
      onApplyFilter(colKey, null);
    }
    onClose();
  };

  const handleClear = () => {
    onApplyFilter(colKey, null);
    onClose();
  };

  const span =
    facet?.excel_max !== null &&
    facet?.excel_max !== undefined &&
    facet?.excel_min !== null &&
    facet?.excel_min !== undefined
      ? Math.max(0.01, facet.excel_max - facet.excel_min)
      : 10;

  return (
    <div
      dir="rtl"
      className="fixed inset-0 z-50 bg-slate-900/35 backdrop-blur-[1px] flex items-center justify-center p-3"
      onClick={onClose}
    >
      <div
        id="excel-autofilter-dialog"
        data-testid="excel-autofilter-dialog"
        className="w-full max-w-lg bg-white border border-slate-300 rounded-xl shadow-2xl overflow-hidden flex flex-col max-h-[88vh]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Top Excel AutoFilter Header */}
        <div className="px-4 py-2.5 bg-slate-900 text-slate-100 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <span className="px-2 py-0.5 rounded bg-amber-400 text-slate-950 font-mono text-xs font-extrabold shrink-0">
              {facet?.excel_letter || 'COL'}
            </span>
            <div className="min-w-0">
              <div className="font-mono text-xs font-extrabold text-white truncate" dir="ltr">
                {facet?.name || colKey}
              </div>
              <div className="text-[11px] text-slate-300 truncate">
                {facet?.persian_label || 'فیلتر ستون اکسل'} · استخر فعلی:{' '}
                <b className="font-mono text-amber-300">{contextRows.toLocaleString()}</b> ردیف
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded hover:bg-slate-800 text-slate-300 hover:text-white"
            aria-label="بستن پنجره فیلتر"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Target Day Quick Lock Bar */}
        {facet && facet.target_value && (
          <div className="px-3.5 py-2 bg-amber-50 border-b border-amber-200 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-1.5 min-w-0">
              <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-600 shrink-0" />
              <span className="text-amber-900 font-semibold">مقدار روز هدف ({targetDate}):</span>
              <span
                dir="ltr"
                className="px-2 py-0.5 rounded bg-white border border-amber-300 font-mono font-extrabold text-slate-900"
              >
                {facet.target_value}
              </span>
              <span dir="ltr" className="font-mono text-[11px] text-slate-600">
                (<b className="text-emerald-700">{facet.target_up_count ?? 0}U</b> /{' '}
                <b className="text-rose-600">{facet.target_down_count ?? 0}D</b>)
              </span>
            </div>

            <button
              id="autofilter-lock-target-btn"
              type="button"
              onClick={handleLockToTarget}
              className="h-7 px-2.5 rounded-md bg-amber-500 hover:bg-amber-600 text-slate-950 text-[11px] font-extrabold flex items-center gap-1 shadow-xs"
            >
              <Lock className="h-3 w-3" />
              <span>قفل روی مقدار روز هدف ★</span>
            </button>
          </div>
        )}

        {/* Bounded Numeric Range Section (Strictly Clamped to Excel Min..Max) */}
        {facet?.has_numeric && facet.excel_min !== null && facet.excel_max !== null && (
          <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-bold text-slate-700">
                فیلتر بازه عددی در محدوده دیتای اکسل:
              </span>
              <span dir="ltr" className="font-mono text-[11px] text-sky-800 bg-sky-50 border border-sky-200 rounded px-2 py-0.5">
                Excel Bounds: [{facet.excel_min} .. {facet.excel_max}]
              </span>
            </div>

            <div className="grid grid-cols-3 gap-2" dir="ltr">
              <div>
                <label className="block text-[10px] text-slate-500 font-mono mb-0.5">
                  Min (≥ {facet.excel_min})
                </label>
                <input
                  id="autofilter-min-input"
                  type="number"
                  step="any"
                  min={facet.excel_min}
                  max={facet.excel_max}
                  value={minVal}
                  onChange={(e) => {
                    setMinVal(e.target.value);
                    setTolVal('');
                    setSelectedValues([]);
                    setLockTarget(false);
                  }}
                  placeholder={String(facet.excel_min)}
                  className="h-7 w-full rounded border border-slate-300 bg-white px-2 font-mono text-xs text-slate-900 focus:outline-none focus:ring-1 focus:ring-sky-600"
                />
              </div>

              <div>
                <label className="block text-[10px] text-slate-500 font-mono mb-0.5">
                  Max (≤ {facet.excel_max})
                </label>
                <input
                  id="autofilter-max-input"
                  type="number"
                  step="any"
                  min={facet.excel_min}
                  max={facet.excel_max}
                  value={maxVal}
                  onChange={(e) => {
                    setMaxVal(e.target.value);
                    setTolVal('');
                    setSelectedValues([]);
                    setLockTarget(false);
                  }}
                  placeholder={String(facet.excel_max)}
                  className="h-7 w-full rounded border border-slate-300 bg-white px-2 font-mono text-xs text-slate-900 focus:outline-none focus:ring-1 focus:ring-sky-600"
                />
              </div>

              <div>
                <label className="block text-[10px] text-slate-500 font-mono mb-0.5">
                  Target ± Tol
                </label>
                <input
                  id="autofilter-tol-input"
                  type="number"
                  step="any"
                  min={0}
                  value={tolVal}
                  onChange={(e) => {
                    setTolVal(e.target.value);
                    setMinVal('');
                    setMaxVal('');
                    setSelectedValues([]);
                    setLockTarget(false);
                  }}
                  placeholder="± دامنه هدف"
                  className="h-7 w-full rounded border border-sky-300 bg-white px-2 font-mono text-xs text-sky-900 focus:outline-none focus:ring-1 focus:ring-sky-600"
                />
              </div>
            </div>

            {facet.target_num !== null && (
              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                <span className="text-[11px] text-slate-500">انتخاب سریع اطراف هدف ({facet.target_num}):</span>
                {facet.kind === 'discrete_numeric' && span <= 30
                  ? [0, 1, 2, 3].map((t) => (
                      <button
                        key={t}
                        type="button"
                        onClick={() => handleQuickTolerance(t)}
                        className="px-2 py-0.5 rounded border border-sky-300 bg-white hover:bg-sky-50 text-sky-800 font-mono text-[11px] font-bold"
                      >
                        {t === 0 ? 'دقیق (±0)' : `±${t}`}
                      </button>
                    ))
                  : [0.03, 0.06, 0.1, 0.15].map((pct) => {
                      const t = Number((span * pct).toFixed(3));
                      return (
                        <button
                          key={pct}
                          type="button"
                          onClick={() => handleQuickTolerance(t)}
                          className="px-2 py-0.5 rounded border border-sky-300 bg-white hover:bg-sky-50 text-sky-800 font-mono text-[11px] font-bold"
                        >
                          ±{t} ({Math.round(pct * 100)}%)
                        </button>
                      );
                    })}
              </div>
            )}
          </div>
        )}

        {/* Search & Bulk Select Bar */}
        <div className="px-3.5 py-2 border-b border-slate-200 flex flex-wrap items-center gap-2 bg-white">
          <div className="relative flex-1 min-w-[170px]">
            <Search className="h-3.5 w-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              id="autofilter-search-input"
              dir="ltr"
              type="text"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder={`Search ${facet?.total_distinct ?? ''} Excel values...`}
              className="h-7 w-full rounded border border-slate-300 pl-8 pr-2 font-mono text-xs text-slate-800 focus:outline-none focus:ring-1 focus:ring-sky-600"
            />
          </div>

          <button
            type="button"
            onClick={() => {
              setLockTarget(false);
              setMinVal('');
              setMaxVal('');
              setTolVal('');
              setSelectedValues(options.map((o) => o.value));
            }}
            className="h-7 px-2 rounded border border-slate-300 bg-slate-50 hover:bg-slate-100 text-[11px] font-semibold text-slate-700"
          >
            انتخاب همه ({options.length})
          </button>

          <button
            type="button"
            onClick={() => {
              setSelectedValues([]);
              setLockTarget(false);
            }}
            className="h-7 px-2 rounded border border-slate-300 bg-slate-50 hover:bg-slate-100 text-[11px] font-semibold text-slate-600"
          >
            لغو تیک‌ها
          </button>

          <label className="inline-flex items-center gap-1 text-[11px] font-bold text-rose-700 cursor-pointer select-none px-1">
            <input
              type="checkbox"
              checked={negate}
              onChange={(e) => setNegate(e.target.checked)}
              className="accent-rose-600"
            />
            <span>حالت معکوس (NOT ≠)</span>
          </label>
        </div>

        {/* Excel Values Multi-Select Checkbox List with Exact UP & DOWN Counts */}
        <div className="flex-1 overflow-y-auto divide-y divide-slate-100 min-h-[180px] max-h-[320px] bg-white">
          {loading && options.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-400">در حال خواندن مقادیر از DuckDB...</div>
          ) : options.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-400">مقداری مطابق جستجو یافت نشد.</div>
          ) : (
            options.map((opt) => {
              const checked = selectedValues.includes(opt.value) || (lockTarget && opt.is_target);
              return (
                <label
                  key={opt.value}
                  className={`px-3.5 py-1.5 flex items-center justify-between gap-2 cursor-pointer text-xs transition-colors ${
                    checked
                      ? 'bg-sky-50/90 font-bold'
                      : opt.is_target
                      ? 'bg-amber-50/50 hover:bg-amber-50'
                      : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0" dir="ltr">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleValue(opt.value)}
                      className="h-3.5 w-3.5 rounded border-slate-300 accent-sky-700 cursor-pointer shrink-0"
                    />
                    {opt.is_target && (
                      <span className="px-1 py-0.2 rounded bg-amber-300 text-amber-950 text-[10px] font-extrabold shrink-0">
                        ★ هدف
                      </span>
                    )}
                    <span className="font-mono text-slate-900 truncate">{opt.value}</span>
                  </div>

                  {/* Per-Value Exact UP and DOWN Database Counts */}
                  <div className="flex items-center gap-1.5 font-mono text-[11px] shrink-0" dir="ltr">
                    <span className="px-1.5 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold">
                      UP {opt.up_count}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-rose-50 border border-rose-200 text-rose-700 font-bold">
                      DN {opt.down_count}
                    </span>
                    <span
                      className={`w-12 text-right font-bold ${
                        opt.dominant_dir === 'UP'
                          ? 'text-emerald-700'
                          : opt.dominant_dir === 'DOWN'
                          ? 'text-rose-700'
                          : 'text-slate-500'
                      }`}
                    >
                      {opt.count > 0 ? `${opt.win_rate_pct}%` : '—'}
                    </span>
                    <span className="text-slate-400 w-10 text-right">({opt.count})</span>
                  </div>
                </label>
              );
            })
          )}
        </div>

        {/* Footer Summary & Apply / Clear Buttons */}
        <div className="px-3.5 py-2.5 bg-slate-50 border-t border-slate-200 flex flex-wrap items-center justify-between gap-2">
          <div className="text-[11px] text-slate-600 font-mono" dir="ltr">
            {checkedPreview ? (
              <span>
                Selected ({selectedValues.length}):{' '}
                <b className="text-emerald-700">UP {checkedPreview.u}</b> /{' '}
                <b className="text-rose-600">DN {checkedPreview.d}</b> ({checkedPreview.wr}% · N=
                {checkedPreview.tot})
              </span>
            ) : (
              <span className="font-sans text-slate-500">
                چند انتخابی (OR داخل ستون · AND بین ۹۴ ستون)
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {existing && (
              <button
                id="autofilter-clear-btn"
                type="button"
                onClick={handleClear}
                className="h-8 px-3 rounded-md border border-rose-300 bg-white hover:bg-rose-50 text-rose-700 text-xs font-bold flex items-center gap-1"
              >
                <Eraser className="h-3.5 w-3.5" />
                <span>حذف فیلتر ستون</span>
              </button>
            )}

            <button
              id="autofilter-apply-btn"
              type="button"
              onClick={handleConfirmApply}
              className="h-8 px-4 rounded-md bg-sky-700 hover:bg-sky-800 text-white text-xs font-extrabold flex items-center gap-1.5 shadow-xs"
            >
              <Check className="h-3.5 w-3.5" />
              <span>اعمال فیلتر اکسل</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

/* Reusable Column Header AutoFilter Trigger Button for Tables */
export const ColumnHeaderFilterBtn: React.FC<{
  label: string;
  excelLetter?: string;
  colKey: string;
  activeFilter?: ManualFilterInput | null;
  onOpen: (colKey: string) => void;
  align?: 'left' | 'center' | 'right';
}> = ({ label, excelLetter, colKey, activeFilter, onOpen, align = 'center' }) => {
  const isFiltered = Boolean(activeFilter && activeFilter.enabled);
  const justifyCls =
    align === 'right'
      ? 'justify-start'
      : align === 'left'
      ? 'justify-end'
      : 'justify-center';

  return (
    <button
      type="button"
      onClick={() => onOpen(colKey)}
      title={`فیلتر اکسل ستون ${excelLetter ? `${excelLetter}:` : ''}${label}`}
      className={`w-full inline-flex items-center gap-1 ${justifyCls} group px-1 py-0.5 rounded transition-colors ${
        isFiltered
          ? 'bg-amber-200/80 text-slate-950 font-extrabold'
          : 'hover:bg-slate-200/70 text-slate-600'
      }`}
    >
      {excelLetter && (
        <span className="text-[9px] text-sky-700 font-mono font-bold">{excelLetter}</span>
      )}
      <span className="truncate">{label}</span>
      <Filter
        className={`h-2.5 w-2.5 shrink-0 ${
          isFiltered ? 'text-sky-800 fill-sky-700' : 'text-slate-400 group-hover:text-slate-700'
        }`}
      />
    </button>
  );
};
