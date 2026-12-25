import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { FolderUp, Sparkles, X } from 'lucide-react';
import { api } from './api';
import { AutoRunTab } from './components/AutoRunTab';
import { CollapsibleProvider } from './components/CollapsibleBox';
import { DailyReportTab } from './components/DailyReportTab';
import { HeaderBar } from './components/HeaderBar';
import { ManualDayTab } from './components/ManualDayTab';
import { PriorityFormulaPanel } from './components/PriorityFormulaPanel';
import { PriorityOptimizerTab } from './components/PriorityOptimizerTab';
import { ProfileSettingsModal } from './components/ProfileSettingsModal';
import { StickyTargetNavBar } from './components/StickyTargetNavBar';
import { WeeklyScheduleTab } from './components/WeeklyScheduleTab';
import {
  ActiveTab,
  AutoPilotExecutionMode,
  AutoRunResponse,
  ChainStep,
  ColumnDefaultTolerance,
  ColumnSchemaItem,
  DatasetAudit,
  DatasetProfile,
  KalshiScalingMode,
  ManualDayResponse,
  ManualFilterInput,
  PriceSyncStatus,
  PriorityChain,
  TimeframeMode,
  WeeklyScheduleResponse,
} from './types';

interface WorkingChainDraft {
  chainId: string;
  steps: ChainStep[];
  order_mode: 'priority' | 'largest_freq';
}

export const LOCKED_SILVER_DAILY_BASE1_STEPS: ChainStep[] = [
  { col_key: 'DAY', mode: 'exact', tolerance: 0, enabled: true },
  { col_key: 'Fast5_Yang', mode: 'range', tolerance: 2.8724, enabled: true },
  { col_key: 'Air_Score', mode: 'range', tolerance: 1.2312, enabled: true },
  { col_key: 'Opposite_Weight', mode: 'range', tolerance: 5.44, enabled: true },
  { col_key: 'Opposite_Count', mode: 'range', tolerance: 2, enabled: true },
  { col_key: 'Earth_Count', mode: 'range', tolerance: 1, enabled: true },
];

export const LOCKED_SILVER_WEEKLY_BASE1_STEPS: ChainStep[] = [
  { col_key: 'Friend_Weight', mode: 'range', tolerance: 9.36, enabled: true },
  { col_key: 'Channel_C_Score', mode: 'range', tolerance: 11.19, enabled: true },
  { col_key: 'ELE-PRIM-2', mode: 'range', tolerance: 2, enabled: true },
  { col_key: 'Yin_Score', mode: 'range', tolerance: 10.5332, enabled: true },
  { col_key: 'Channel_B_Score', mode: 'range', tolerance: 23.98, enabled: true },
];

export const App: React.FC = () => {
  const emptyUploadInputRef = useRef<HTMLInputElement | null>(null);
  const [timeframe, setTimeframe] = useState<TimeframeMode>('daily');
  const [activeTab, setActiveTab] = useState<ActiveTab>('manual');
  const [allColumns, setAllColumns] = useState<ColumnSchemaItem[]>([]);

  const [profiles, setProfiles] = useState<DatasetProfile[]>([]);
  const [activeProfileId, setActiveProfileId] = useState<string>('silver');
  const [audit, setAudit] = useState<DatasetAudit | null>(null);
  const [hasServiceAccountEnv, setHasServiceAccountEnv] = useState<boolean>(false);

  // Header switch: شمول تاریخ خودِ روز / هفته (controls Manual grid pool; Auto, Weekly & Kalshi Targets are always leak-safe Date < Target)
  const [includeToday, setIncludeToday] = useState<boolean>(false);
  const [targetDate, setTargetDate] = useState<string>('2026-12-23');

  // Shared Kalshi Silver Barbell Target & Strike Ladder controls ($0.25 daily / $1.00 weekly)
  const [customBasePrice, setCustomBasePrice] = useState<number | null>(null);
  const [kalshiScalingMode, setKalshiScalingMode] = useState<KalshiScalingMode>('pct');
  const [kalshiStrikeStep, setKalshiStrikeStep] = useState<number>(0.25);

  // Tab 1: فیلتر دستی و Excel AutoFilter states
  const [dayFilter, setDayFilter] = useState<string>('TARGET_DAY');
  const [dateSearch, setDateSearch] = useState<string>('');
  const [manualFilters, setManualFilters] = useState<ManualFilterInput[]>([]);
  const [extraCols, setExtraCols] = useState<string[]>([]);
  const [fullColumns, setFullColumns] = useState<boolean>(false);
  const [page, setPage] = useState<number>(1);
  const [manualData, setManualData] = useState<ManualDayResponse | null>(null);

  // Priority Chains, Empirical Column Defaults & Live Working Draft states
  const [chainsByTf, setChainsByTf] = useState<Record<TimeframeMode, PriorityChain[]>>({
    daily: [],
    weekly: [],
  });
  const [colDefaultsByTf, setColDefaultsByTf] = useState<
    Record<TimeframeMode, Record<string, ColumnDefaultTolerance>>
  >({
    daily: {},
    weekly: {},
  });
  const [activeChainIdByTf, setActiveChainIdByTf] = useState<Record<TimeframeMode, string>>({
    daily: 'silver-weekly-90plus',
    weekly: 'silver-weekly-raw-default',
  });
  const [chains, setChains] = useState<PriorityChain[]>([]);
  const [activeChainId, setActiveChainId] = useState<string>('silver-weekly-90plus');
  const [workingDraft, setWorkingDraft] = useState<WorkingChainDraft | null>(null);
  const [minSamples, setMinSamples] = useState<number>(5);
  const [autoData, setAutoData] = useState<AutoRunResponse | null>(null);

  const [weeklyWindow, setWeeklyWindow] = useState<string>('1m');
  const [includePending52, setIncludePending52] = useState<boolean>(true);
  const [weeklyData, setWeeklyData] = useState<WeeklyScheduleResponse | null>(null);

  // Sync / Upload / Settings / Auth Lock / AutoPilot Header Badge & SI=F Price Sync states
  const [isSyncing, setIsSyncing] = useState(false);
  const [isSyncingPrices, setIsSyncingPrices] = useState(false);
  const [priceSyncStatus, setPriceSyncStatus] = useState<PriceSyncStatus | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [authEnabled, setAuthEnabled] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [autoPilotBadge, setAutoPilotBadge] = useState<{
    enabled: boolean;
    executionMode: AutoPilotExecutionMode;
    openPositionsCount: number;
  }>({
    enabled: false,
    executionMode: 'DRY_RUN',
    openPositionsCount: 0,
  });
  const [toast, setToast] = useState<{ msg: string; isError: boolean } | null>(null);

  const notify = useCallback((msg: string, isError = false) => {
    setToast({ msg, isError });
    setTimeout(() => {
      setToast((prev) => (prev?.msg === msg ? null : prev));
    }, 5000);
  }, []);

  const refreshAutoPilotBadge = useCallback(async () => {
    try {
      const st = await api.getAutoPilotStatus();
      setAutoPilotBadge({
        enabled: Boolean(st.config?.enabled),
        executionMode: st.config?.execution_mode || 'DRY_RUN',
        openPositionsCount: Number(st.open_positions_count || 0),
      });
      if (st.price_sync) {
        setPriceSyncStatus(st.price_sync);
      }
    } catch {
      // Non-fatal badge poll
    }
  }, []);

  const handleSelectTargetDate = useCallback((nextDate: string) => {
    setPage(1);
    setCustomBasePrice(null);
    setTargetDate(nextDate);
  }, []);

  const handleSwitchTimeframe = useCallback(
    async (nextTf: TimeframeMode, explicitTargetDate?: string) => {
      if (nextTf === timeframe) {
        if (explicitTargetDate) {
          handleSelectTargetDate(explicitTargetDate);
        }
        return;
      }
      if (nextTf === 'weekly' && audit && (audit.weekly_rows ?? 0) === 0) {
        notify('این دیتاست ردیف WEEKLY ندارد؛ ابتدا دیتاست کامل روزانه+هفتگی نقره را انتخاب کنید.', true);
        return;
      }
      try {
        let tfChains = chainsByTf[nextTf];
        let tfActiveId = activeChainIdByTf[nextTf];
        if (!tfChains || tfChains.length === 0) {
          const chainRes = await api.getPriorityChains(nextTf);
          tfChains = chainRes.chains;
          tfActiveId = chainRes.active_chain_id;
          setChainsByTf((prev) => ({ ...prev, [nextTf]: tfChains }));
          setActiveChainIdByTf((prev) => ({ ...prev, [nextTf]: tfActiveId }));
          if (chainRes.column_defaults) {
            setColDefaultsByTf((prev) => ({
              ...prev,
              [nextTf]: chainRes.column_defaults || {},
            }));
          }
        }
        const tfActiveChain = tfChains.find((c) => c.id === tfActiveId) || tfChains[0] || null;
        const nextTarget =
          explicitTargetDate ||
          (nextTf === 'weekly'
            ? audit?.weekly_first_pending_date ||
              audit?.weekly_last_settled_date ||
              audit?.weekly_max_date ||
              '2026-12-25'
            : audit?.last_settled_date || audit?.max_date || '2026-12-23');

        setWorkingDraft(null);
        setTimeframe(nextTf);
        setChains(tfChains);
        setActiveChainId(tfActiveId);
        setMinSamples(tfActiveChain?.min_samples ?? 5);
        setCustomBasePrice(null);
        setManualFilters([]);
        setIncludeToday(false);
        setPage(1);
        setDayFilter(nextTf === 'weekly' ? 'ALL' : 'TARGET_DAY');
        setKalshiStrikeStep(nextTf === 'weekly' ? 1 : 0.25);
        setWeeklyWindow((prev) => {
          if (nextTf === 'weekly' && prev === '1m') return '3m';
          if (nextTf === 'daily' && prev === '2y') return '1m';
          return prev;
        });
        setTargetDate(nextTarget);
      } catch (err: unknown) {
        notify(err instanceof Error ? err.message : 'خطا در تغییر افق زمانی', true);
      }
    },
    [timeframe, audit, chainsByTf, activeChainIdByTf, handleSelectTargetDate, notify]
  );

  const loadInitial = useCallback(async () => {
    try {
      const [schemaRes, profRes, dailyChainRes, weeklyChainRes, authRes, apRes, psRes] =
        await Promise.all([
          api.getSchema(),
          api.getProfiles(),
          api.getPriorityChains('daily'),
          api.getPriorityChains('weekly'),
          api.getAuthStatus().catch(() => ({ auth_enabled: false, authenticated: true })),
          api.getAutoPilotStatus().catch(() => null),
          api.getPriceSyncStatus().catch(() => null),
        ]);
      setAuthEnabled(Boolean(authRes.auth_enabled));
      if (apRes) {
        setAutoPilotBadge({
          enabled: Boolean(apRes.config?.enabled),
          executionMode: apRes.config?.execution_mode || 'DRY_RUN',
          openPositionsCount: Number(apRes.open_positions_count || 0),
        });
        if (apRes.price_sync) {
          setPriceSyncStatus(apRes.price_sync);
        }
      }
      if (psRes?.price_sync) {
        setPriceSyncStatus(psRes.price_sync);
      }
      setAllColumns(schemaRes.columns);
      setProfiles(profRes.profiles);
      setActiveProfileId(profRes.active_profile_id);
      setHasServiceAccountEnv(profRes.has_service_account_env);
      if (profRes.active_audit) {
        setAudit(profRes.active_audit);
        setTargetDate(
          profRes.active_audit.last_settled_date || profRes.active_audit.max_date || '2026-12-23'
        );
      } else {
        setAudit(null);
        setAutoData(null);
        setWeeklyData(null);
        setManualData(null);
      }
      setChainsByTf({
        daily: dailyChainRes.chains,
        weekly: weeklyChainRes.chains,
      });
      setColDefaultsByTf({
        daily: dailyChainRes.column_defaults || {},
        weekly: weeklyChainRes.column_defaults || {},
      });
      setActiveChainIdByTf({
        daily: dailyChainRes.active_chain_id,
        weekly: weeklyChainRes.active_chain_id,
      });
      setChains(dailyChainRes.chains);
      setActiveChainId(dailyChainRes.active_chain_id);
      setWorkingDraft(null);
      setMinSamples(dailyChainRes.active_chain?.min_samples ?? 5);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در راه‌اندازی اولیه', true);
    }
  }, [notify]);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    refreshAutoPilotBadge();
    const timer = window.setInterval(refreshAutoPilotBadge, 30000);
    return () => window.clearInterval(timer);
  }, [activeTab, refreshAutoPilotBadge]);

  const activeChain = chains.find((c) => c.id === activeChainId) || chains[0] || null;

  // Fallback starter steps when user selects an empty discovery slot before saving into it
  const starterBuiltinSteps = useMemo(() => {
    const base = chains.find((c) => c.locked_builtin && !c.is_ensemble) || chains[0];
    if (base?.steps && base.steps.length > 0) return base.steps;
    return timeframe === 'weekly' ? LOCKED_SILVER_WEEKLY_BASE1_STEPS : LOCKED_SILVER_DAILY_BASE1_STEPS;
  }, [chains, timeframe]);

  const effectiveSteps = useMemo<ChainStep[]>(() => {
    if (!activeChain || activeChain.is_ensemble) return [];
    if (workingDraft && workingDraft.chainId === activeChain.id) {
      return workingDraft.steps;
    }
    if (activeChain.is_empty && (!activeChain.steps || activeChain.steps.length === 0)) {
      return starterBuiltinSteps;
    }
    return activeChain.steps || [];
  }, [activeChain, workingDraft, starterBuiltinSteps]);

  const effectiveOrderMode = useMemo<'priority' | 'largest_freq'>(() => {
    if (workingDraft && activeChain && workingDraft.chainId === activeChain.id) {
      return workingDraft.order_mode;
    }
    return activeChain?.order_mode || 'priority';
  }, [activeChain, workingDraft]);

  const effectiveActiveChain = useMemo<PriorityChain | null>(() => {
    if (!activeChain) return null;
    return {
      ...activeChain,
      steps: effectiveSteps,
      order_mode: effectiveOrderMode,
      min_samples: minSamples,
    };
  }, [activeChain, effectiveSteps, effectiveOrderMode, minSamples]);

  const hasDataset = Boolean(audit);

  // Always keep Live Auto-Narrowing fresh for the Sticky Target Bar AND Auto Tab (~1ms query)
  const refreshAuto = useCallback(async () => {
    if (!hasDataset || !activeProfileId || !activeChain) return;
    try {
      const res = await api.runAutoNarrowing({
        profile_id: activeProfileId,
        chain_id: activeChain.id,
        timeframe,
        target_date: targetDate,
        include_today: false,
        min_samples: minSamples,
        max_cap: activeChain.max_cap ?? null,
        order_mode: effectiveOrderMode,
        method_badge: activeChain.method_badge,
        steps: activeChain.is_ensemble ? undefined : effectiveSteps,
      });
      setAutoData(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در اجرای خودکار هدف', true);
    }
  }, [
    hasDataset,
    activeProfileId,
    timeframe,
    targetDate,
    minSamples,
    activeChain,
    effectiveOrderMode,
    effectiveSteps,
    notify,
  ]);

  useEffect(() => {
    refreshAuto();
  }, [refreshAuto]);

  // Always keep Live Win/Loss Scorecard & Weekly Schedule synced (~5-8ms query)
  const refreshWeekly = useCallback(async () => {
    if (!hasDataset || !activeProfileId || !activeChain) return;
    try {
      const res = await api.getWeeklySchedule({
        profile_id: activeProfileId,
        chain_id: activeChain.id,
        timeframe,
        window: weeklyWindow,
        min_samples: minSamples,
        max_cap: activeChain.max_cap ?? null,
        order_mode: effectiveOrderMode,
        include_pending_52: includePending52,
        steps: activeChain.is_ensemble ? undefined : effectiveSteps,
        scaling_mode: kalshiScalingMode,
      });
      setWeeklyData(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در محاسبه کارنامه', true);
    }
  }, [
    hasDataset,
    activeProfileId,
    timeframe,
    weeklyWindow,
    minSamples,
    activeChain,
    effectiveOrderMode,
    effectiveSteps,
    includePending52,
    kalshiScalingMode,
    notify,
  ]);

  useEffect(() => {
    refreshWeekly();
  }, [refreshWeekly]);

  // Refresh Manual Query whenever activeTab is manual (or filters/target/timeframe change)
  const refreshManual = useCallback(async () => {
    if (!hasDataset || !activeProfileId) return;
    try {
      const res = await api.queryManualDay({
        profile_id: activeProfileId,
        timeframe,
        target_date: targetDate,
        day_filter: dayFilter,
        include_today: includeToday,
        filters: manualFilters,
        date_search: dateSearch,
        page,
        page_size: 20,
        full_columns: fullColumns,
        extra_dropdown_cols: extraCols,
      });
      setManualData(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در اجرای فیلتر دستی اکسل', true);
    }
  }, [
    hasDataset,
    activeProfileId,
    timeframe,
    targetDate,
    dayFilter,
    includeToday,
    manualFilters,
    dateSearch,
    page,
    fullColumns,
    extraCols,
    notify,
  ]);

  useEffect(() => {
    if (activeTab === 'manual') {
      refreshManual();
    }
  }, [activeTab, refreshManual]);

  // Copy applied steps of the active Priority Chain on Target Day/Week T directly into Manual Excel AutoFilters!
  const handleCopyChainToManualFilters = useCallback(() => {
    if (!autoData || autoData.is_ensemble || activeChain?.is_ensemble) return;
    const appliedSteps = autoData.steps.filter((s) => s.status === 'APPLIED');
    let nextDayFilter = 'ALL';
    const nextFilters: ManualFilterInput[] = [];
    const nextExtras = new Set<string>(extraCols);

    for (const st of appliedSteps) {
      if (st.col_key === 'DAY' && timeframe === 'daily') {
        nextDayFilter = 'TARGET_DAY';
        continue;
      }
      if (st.tolerance > 0) {
        nextFilters.push({
          col_key: st.col_key,
          mode: 'range',
          values: [],
          tolerance: st.tolerance,
          enabled: true,
        });
      } else {
        const rawTargetVal = autoData.target_row.cells[st.col_key] || st.applied_value;
        if (rawTargetVal) {
          nextFilters.push({
            col_key: st.col_key,
            mode: 'categorical',
            values: [rawTargetVal],
            lock_target: true,
            enabled: true,
          });
        }
      }
      nextExtras.add(st.col_key);
    }

    setDayFilter(nextDayFilter);
    setExtraCols(Array.from(nextExtras));
    setManualFilters(nextFilters);
    setIncludeToday(false);
    setPage(1);
    setActiveTab('manual');
    notify(
      `${appliedSteps.length} پله اعمال‌شده ${timeframe === 'weekly' ? 'هفته' : 'روز'} ${autoData.target_date} (${autoData.up_count}U/${autoData.down_count}D) به پنل فیلتر دستی AutoFilter منتقل شد.`
    );
  }, [autoData, activeChain?.is_ensemble, extraCols, timeframe, notify]);

  const handleSync = async () => {
    setIsSyncing(true);
    try {
      const res = await api.syncDataset(activeProfileId);
      setAudit(res.audit);
      setProfiles((prev) => prev.map((p) => (p.id === res.profile.id ? res.profile : p)));
      notify(res.message);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در به‌روزرسانی از شیت‌ها', true);
    } finally {
      setIsSyncing(false);
    }
  };

  const handleSyncPrices = async () => {
    setIsSyncingPrices(true);
    try {
      const res = await api.syncSilverPrices(activeProfileId);
      if (res.price_sync) {
        setPriceSyncStatus(res.price_sync);
      }
      if (res.audit) {
        const prevSettled = audit?.last_settled_date;
        setAudit(res.audit);
        if (
          timeframe === 'daily' &&
          res.updated &&
          res.audit.last_settled_date &&
          (targetDate === prevSettled || res.newly_settled_dates.includes(targetDate))
        ) {
          handleSelectTargetDate(res.audit.last_settled_date);
        }
      }
      await Promise.all([refreshAuto(), refreshWeekly(), refreshManual()]);
      notify(res.message);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در آپدیت قیمت روزانه نقره (SI=F)', true);
    } finally {
      setIsSyncingPrices(false);
    }
  };

  const handleUploadFile = async (file: File) => {
    setIsUploading(true);
    try {
      const res = await api.uploadDataset(activeProfileId, file);
      setAudit(res.audit);
      setProfiles((prev) => prev.map((p) => (p.id === res.profile.id ? res.profile : p)));
      if (timeframe === 'weekly' && (res.audit.weekly_rows ?? 0) === 0) {
        await handleSwitchTimeframe('daily', res.audit.last_settled_date || res.audit.max_date);
      } else if (timeframe === 'weekly') {
        if (res.audit.weekly_first_pending_date || res.audit.weekly_last_settled_date) {
          handleSelectTargetDate(
            res.audit.weekly_first_pending_date || res.audit.weekly_last_settled_date || targetDate
          );
        }
      } else if (res.audit.last_settled_date || res.audit.max_date) {
        handleSelectTargetDate(res.audit.last_settled_date || res.audit.max_date);
      }
      const [dCh, wCh] = await Promise.all([
        api.getPriorityChains('daily', activeProfileId),
        api.getPriorityChains('weekly', activeProfileId),
      ]);
      setColDefaultsByTf({
        daily: dCh.column_defaults || {},
        weekly: wCh.column_defaults || {},
      });
      notify(res.message);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در آپلود فایل اکسل نقره', true);
    } finally {
      setIsUploading(false);
    }
  };

  const handleSaveChain = useCallback(
    async (payload: {
      chain_id?: string;
      name?: string;
      method_badge?: string;
      order_mode?: 'priority' | 'largest_freq';
      min_samples?: number;
      max_cap?: number | null;
      steps?: ChainStep[];
      reset_defaults?: boolean;
      delete_chain_id?: string;
    }) => {
      try {
        const res = await api.savePriorityChain({ ...payload, timeframe });
        setWorkingDraft(null);
        setChainsByTf((prev) => ({ ...prev, [timeframe]: res.chains }));
        setActiveChainIdByTf((prev) => ({ ...prev, [timeframe]: res.active_chain_id }));
        if (res.column_defaults) {
          setColDefaultsByTf((prev) => ({
            ...prev,
            [timeframe]: res.column_defaults || prev[timeframe],
          }));
        }
        setChains(res.chains);
        setActiveChainId(res.active_chain_id);
        setMinSamples(res.active_chain?.min_samples ?? 5);
      } catch (err: unknown) {
        notify(err instanceof Error ? err.message : 'خطا در ذخیره فرمول اولویت', true);
        throw err;
      }
    },
    [timeframe, notify]
  );

  const handleUpdateWorkingChain = useCallback(
    async (patch: {
      steps?: ChainStep[];
      min_samples?: number;
      order_mode?: 'priority' | 'largest_freq';
    }) => {
      if (!activeChain || activeChain.is_ensemble) return;
      const nextSteps = patch.steps ?? effectiveSteps;
      const nextOrderMode = patch.order_mode ?? effectiveOrderMode;
      const nextMinSamples = patch.min_samples ?? minSamples;

      if (patch.min_samples !== undefined) {
        setMinSamples(patch.min_samples);
      }

      // Locked built-in formulas (and empty discovery placeholders prior to explicit slot save)
      // update live in memory without mutating protected built-ins on disk
      if (activeChain.locked_builtin || activeChain.is_empty) {
        if (activeChain.locked_builtin) {
          const norm = (arr: ChainStep[]) =>
            arr.map((s) => ({
              col_key: s.col_key,
              mode: s.mode,
              tolerance: Number(s.tolerance || 0),
              enabled: s.enabled !== false,
            }));
          const sameAsLocked =
            JSON.stringify(norm(nextSteps)) === JSON.stringify(norm(activeChain.steps || [])) &&
            nextOrderMode === (activeChain.order_mode || 'priority') &&
            nextMinSamples === (activeChain.min_samples ?? 5);
          if (sameAsLocked) {
            setWorkingDraft(null);
            return;
          }
        }
        setWorkingDraft({
          chainId: activeChain.id,
          steps: nextSteps,
          order_mode: nextOrderMode,
        });
        return;
      }

      // Populated discovery slots & custom formulas persist directly to /app/data/priority_chains.json
      await handleSaveChain({
        chain_id: activeChain.id,
        name: activeChain.name,
        method_badge: activeChain.method_badge,
        order_mode: nextOrderMode,
        min_samples: nextMinSamples,
        max_cap: activeChain.max_cap ?? null,
        steps: nextSteps,
      });
    },
    [activeChain, effectiveSteps, effectiveOrderMode, minSamples, handleSaveChain]
  );

  const handleDownloadXlsx = async () => {
    setIsDownloading(true);
    try {
      await api.downloadXlsx({
        profile_id: activeProfileId,
        chain_id: activeChain?.id,
        timeframe,
        filters: manualFilters,
        target_date: targetDate,
        walk_forward: !includeToday,
        daily_only: timeframe === 'daily',
        day_filter: dayFilter,
        custom_base_price: customBasePrice,
        scaling_mode: kalshiScalingMode,
        strike_step: kalshiStrikeStep,
      });
      notify('خروجی اکسل ۴شیته (.xlsx شامل شیت Kalshi_Targets_Strikes) با موفقیت دانلود شد.');
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در دانلود اکسل', true);
    } finally {
      setIsDownloading(false);
    }
  };

  const handleLogout = async () => {
    setIsLoggingOut(true);
    try {
      await api.logout();
    } catch {
      // Proceed to reload into login gate regardless
    } finally {
      window.location.replace('/');
    }
  };

  const activeProfile = profiles.find((p) => p.id === activeProfileId) || null;
  const isLockedDraftModified = Boolean(
    activeChain?.locked_builtin &&
      !activeChain?.is_ensemble &&
      workingDraft &&
      workingDraft.chainId === activeChain.id
  );

  return (
    <CollapsibleProvider>
      <div dir="rtl" className="min-h-[100dvh] flex flex-col bg-[#F8FAFC] text-slate-900">
        {toast && (
          <div
            className={`fixed bottom-4 left-4 z-50 max-w-md px-3.5 py-2.5 rounded-lg border shadow-lg text-xs font-bold flex items-center justify-between gap-3 ${
              toast.isError
                ? 'bg-rose-50 border-rose-300 text-rose-800'
                : 'bg-white border-sky-300 text-slate-800'
            }`}
          >
            <span>{toast.msg}</span>
            <button
              type="button"
              onClick={() => setToast(null)}
              className="text-slate-400 hover:text-slate-700"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        <HeaderBar
          timeframe={timeframe}
          onChangeTimeframe={(tf) => handleSwitchTimeframe(tf)}
          activeTab={activeTab}
          onChangeTab={setActiveTab}
          includeToday={includeToday}
          onToggleIncludeToday={() => {
            setPage(1);
            setIncludeToday((v) => !v);
          }}
          onSync={handleSync}
          isSyncing={isSyncing}
          onSyncPrices={handleSyncPrices}
          isSyncingPrices={isSyncingPrices}
          priceSyncStatus={priceSyncStatus}
          onUploadFile={handleUploadFile}
          isUploading={isUploading}
          onOpenSettings={() => setSettingsOpen(true)}
          activeProfile={activeProfile}
          audit={audit}
          activeChain={effectiveActiveChain}
          authEnabled={authEnabled}
          onLogout={handleLogout}
          isLoggingOut={isLoggingOut}
          autoPilotEnabled={autoPilotBadge.enabled}
          autoPilotMode={autoPilotBadge.executionMode}
          openReportsCount={autoPilotBadge.openPositionsCount}
        />

        <main className="flex-1 max-w-[1640px] mx-auto w-full px-4 py-3 flex flex-col gap-3">
          {!audit && (
            <section
              data-testid="silver-empty-db-banner"
              className="rounded-xl border border-cyan-300 bg-gradient-to-l from-slate-900 via-slate-800 to-cyan-950 text-slate-100 p-4 shadow-sm flex flex-wrap items-center justify-between gap-4"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-cyan-400/20 border border-cyan-300/50 px-2.5 py-0.5 text-[11px] font-extrabold text-cyan-200">
                    <Sparkles className="h-3.5 w-3.5 text-cyan-300" />
                    <span>XAGUSD · Silver · نقره (ایزوله ۱۰۰٪ از دیتای طلا)</span>
                  </span>
                  <span dir="ltr" className="font-mono text-[11px] text-slate-300">
                    KXSILVERD ($0.25) · KXSILVERW ($1.00) · DRY_RUN Default
                  </span>
                </div>
                <h2 className="text-sm sm:text-base font-extrabold text-white">
                  دیتابیس ۹۴ ستونی نقره آماده بارگذاری است (فاقد هرگونه دیتای پیش‌فرض طلا)
                </h2>
                <p className="text-xs text-slate-300 leading-relaxed">
                  برای فعال‌سازی قیف اولویت ۹۴ ستونی، تابلوی استرایک‌های اعشاری کالشی و بک‌تست Walk-Forward نقره، فایل اکسل نقره (
                  <span dir="ltr" className="font-mono text-cyan-200">.xlsx / .csv</span>) را بارگذاری کنید یا از تنظیمات پروفایل شیت گوگل نقره را متصل نمایید.
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <input
                  ref={emptyUploadInputRef}
                  type="file"
                  accept=".xlsx,.xlsm,.csv"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadFile(f);
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  onClick={() => emptyUploadInputRef.current?.click()}
                  disabled={isUploading}
                  className="h-10 px-4 rounded-lg bg-gradient-to-r from-cyan-400 to-sky-400 hover:from-cyan-300 hover:to-sky-300 text-slate-950 text-xs font-extrabold flex items-center gap-2 shadow transition disabled:opacity-50"
                >
                  <FolderUp className="h-4 w-4" />
                  <span>{isUploading ? 'در حال پردازش اکسل نقره...' : 'آپلود مستقیم فایل اکسل نقره (.xlsx)'}</span>
                </button>
              </div>
            </section>
          )}

          {/* 1. Win/Loss Scorecard + Ordered Priority Column Chain Panel */}
          <PriorityFormulaPanel
            timeframe={timeframe}
            allColumns={allColumns}
            columnDefaults={colDefaultsByTf[timeframe]}
            chains={chains}
            activeChain={activeChain}
            liveAuto={autoData}
            workingSteps={effectiveSteps}
            workingOrderMode={effectiveOrderMode}
            isLockedDraftModified={isLockedDraftModified}
            onRevertLockedDraft={() => {
              setWorkingDraft(null);
              setMinSamples(activeChain?.min_samples ?? 5);
            }}
            formulaConsensus={autoData?.formula_consensus}
            scorecardWindow={weeklyWindow}
            onChangeScorecardWindow={setWeeklyWindow}
            scorecardData={weeklyData}
            minSamples={minSamples}
            onChangeMinSamples={setMinSamples}
            onUpdateWorkingChain={handleUpdateWorkingChain}
            onSaveChain={handleSaveChain}
            onCopyChainToManualFilters={handleCopyChainToManualFilters}
            onOpenWeeklyTab={() => setActiveTab('weekly')}
            onNotify={notify}
          />

          {/* 2. Sticky Target Day & Week Navigation + Live Signal, Consensus & TP2 17:00 Strip */}
          <StickyTargetNavBar
            timeframe={timeframe}
            audit={audit}
            targetDate={targetDate}
            onChangeTargetDate={handleSelectTargetDate}
            liveAuto={autoData}
            activeChainId={activeChain?.id}
            onSelectChainId={(cid) => {
              handleSaveChain({ chain_id: cid }).catch(() => {});
            }}
            customBasePrice={customBasePrice}
            onChangeCustomBasePrice={setCustomBasePrice}
            scalingMode={kalshiScalingMode}
            strikeStep={kalshiStrikeStep}
          />

          {/* 3. Active Mode Content */}
          {activeTab === 'manual' && (
            <ManualDayTab
              profileId={activeProfileId}
              timeframe={timeframe}
              onSwitchTimeframe={handleSwitchTimeframe}
              allColumns={allColumns}
              targetDate={targetDate}
              onChangeTargetDate={handleSelectTargetDate}
              dayFilter={dayFilter}
              onChangeDayFilter={setDayFilter}
              includeToday={includeToday}
              dateSearch={dateSearch}
              onChangeDateSearch={setDateSearch}
              filters={manualFilters}
              onChangeFilters={setManualFilters}
              extraCols={extraCols}
              onChangeExtraCols={setExtraCols}
              fullColumns={fullColumns}
              onSetFullColumns={setFullColumns}
              page={page}
              onChangePage={setPage}
              data={manualData}
              onCopyPriorityChainToManual={handleCopyChainToManualFilters}
              onDownloadXlsx={handleDownloadXlsx}
              isDownloading={isDownloading}
              onNotify={(m) => notify(m)}
              customBasePrice={customBasePrice}
              onChangeCustomBasePrice={setCustomBasePrice}
              scalingMode={kalshiScalingMode}
              onChangeScalingMode={setKalshiScalingMode}
              strikeStep={kalshiStrikeStep}
              onChangeStrikeStep={setKalshiStrikeStep}
            />
          )}

          {activeTab === 'auto' && (
            <AutoRunTab
              timeframe={timeframe}
              activeChainId={activeChain?.id}
              onSelectChainId={(cid) => {
                handleSaveChain({ chain_id: cid }).catch(() => {});
              }}
              onSwitchTimeframe={handleSwitchTimeframe}
              targetDate={targetDate}
              onChangeTargetDate={handleSelectTargetDate}
              data={autoData}
              onCopyToManualFilters={handleCopyChainToManualFilters}
              customBasePrice={customBasePrice}
              onChangeCustomBasePrice={setCustomBasePrice}
              scalingMode={kalshiScalingMode}
              onChangeScalingMode={setKalshiScalingMode}
              strikeStep={kalshiStrikeStep}
              onChangeStrikeStep={setKalshiStrikeStep}
            />
          )}

          {activeTab === 'weekly' && (
            <WeeklyScheduleTab
              profileId={activeProfileId}
              timeframe={timeframe}
              onSwitchTimeframe={handleSwitchTimeframe}
              windowRange={weeklyWindow}
              onChangeWindowRange={setWeeklyWindow}
              includePending52={includePending52}
              onTogglePending52={() => setIncludePending52((v) => !v)}
              minSamples={minSamples}
              activeChain={effectiveActiveChain}
              data={weeklyData}
              onJumpToManualWithDay={(d) => {
                handleSelectTargetDate(d);
                setActiveTab('manual');
              }}
              scalingMode={kalshiScalingMode}
              onChangeScalingMode={setKalshiScalingMode}
              strikeStep={kalshiStrikeStep}
              onChangeStrikeStep={setKalshiStrikeStep}
            />
          )}

          {activeTab === 'optimizer' && (
            <PriorityOptimizerTab
              profileId={activeProfileId}
              timeframe={timeframe}
              targetDate={targetDate}
              allColumns={allColumns}
              activeChain={activeChain}
              chains={chains}
              onSaveChain={handleSaveChain}
              onNotify={notify}
            />
          )}

          {activeTab === 'daily_report' && (
            <DailyReportTab
              dailyChains={chainsByTf.daily}
              weeklyChains={chainsByTf.weekly}
              onAutoPilotStateChange={setAutoPilotBadge}
              onJumpToTargetDate={(tf, dt) => {
                handleSwitchTimeframe(tf, dt).then(() => {
                  setActiveTab('auto');
                });
              }}
              onNotify={notify}
            />
          )}
        </main>

        <ProfileSettingsModal
          isOpen={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          profiles={profiles}
          activeProfileId={activeProfileId}
          hasServiceAccountEnv={hasServiceAccountEnv}
          onSwitchProfile={async (id) => {
            const res = await api.activateProfile(id);
            setWorkingDraft(null);
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            setManualFilters([]);
            setCustomBasePrice(null);
            if (res.active_audit) {
              setAudit(res.active_audit);
              if (timeframe === 'weekly' && (res.active_audit.weekly_rows ?? 0) === 0) {
                await handleSwitchTimeframe(
                  'daily',
                  res.active_audit.last_settled_date || res.active_audit.max_date
                );
              } else if (timeframe === 'weekly') {
                setTargetDate(
                  res.active_audit.weekly_first_pending_date ||
                    res.active_audit.weekly_last_settled_date ||
                    res.active_audit.weekly_max_date ||
                    '2026-12-18'
                );
              } else {
                setTargetDate(res.active_audit.last_settled_date || res.active_audit.max_date);
              }
            } else {
              setAudit(null);
              setAutoData(null);
              setWeeklyData(null);
              setManualData(null);
            }
          }}
          onCreateProfile={async (p) => {
            const res = await api.createProfile(p);
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            setCustomBasePrice(null);
            await loadInitial();
            if (res.sync_error) notify(res.sync_error, true);
            else notify(`پروفایل ${res.profile.name} اضافه شد.`);
          }}
          onDeleteProfile={async (id) => {
            const res = await api.deleteProfile(id);
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            setCustomBasePrice(null);
            await loadInitial();
          }}
        />
      </div>
    </CollapsibleProvider>
  );
};
