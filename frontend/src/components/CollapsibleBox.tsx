import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';

const STORAGE_PREFIX = 'sfp_collapsible_v1_';

interface GlobalCollapseSignal {
  seq: number;
  expanded: boolean;
}

interface CollapsibleContextValue {
  signal: GlobalCollapseSignal | null;
  allExpanded: boolean;
  expandAllBoxes: () => void;
  collapseAllBoxes: () => void;
  toggleAllBoxes: () => void;
}

const CollapsibleContext = createContext<CollapsibleContextValue>({
  signal: null,
  allExpanded: true,
  expandAllBoxes: () => {},
  collapseAllBoxes: () => {},
  toggleAllBoxes: () => {},
});

export const CollapsibleProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [signal, setSignal] = useState<GlobalCollapseSignal | null>(null);
  const [allExpanded, setAllExpanded] = useState<boolean>(true);

  const broadcast = useCallback((expanded: boolean) => {
    setAllExpanded(expanded);
    try {
      for (let i = 0; i < window.localStorage.length; i += 1) {
        const k = window.localStorage.key(i);
        if (k && k.startsWith(STORAGE_PREFIX)) {
          window.localStorage.setItem(k, expanded ? '1' : '0');
        }
      }
    } catch {
      // Ignore storage quota / private mode issues
    }
    setSignal((prev) => ({ seq: (prev?.seq ?? 0) + 1, expanded }));
  }, []);

  const expandAllBoxes = useCallback(() => broadcast(true), [broadcast]);
  const collapseAllBoxes = useCallback(() => broadcast(false), [broadcast]);
  const toggleAllBoxes = useCallback(() => broadcast(!allExpanded), [allExpanded, broadcast]);

  return (
    <CollapsibleContext.Provider
      value={{ signal, allExpanded, expandAllBoxes, collapseAllBoxes, toggleAllBoxes }}
    >
      {children}
    </CollapsibleContext.Provider>
  );
};

export const useCollapsibleGlobal = (): CollapsibleContextValue => useContext(CollapsibleContext);

export interface CollapsibleBoxProps {
  storageKey: string;
  title: React.ReactNode;
  icon?: React.ReactNode;
  summaryPills?: React.ReactNode;
  alwaysShowSummary?: boolean;
  headerRight?: React.ReactNode;
  defaultExpanded?: boolean;
  forceExpandSeq?: number;
  className?: string;
  headerClassName?: string;
  bodyClassName?: string;
  id?: string;
  testId?: string;
  children: React.ReactNode;
}

export const CollapsibleBox: React.FC<CollapsibleBoxProps> = ({
  storageKey,
  title,
  icon,
  summaryPills,
  alwaysShowSummary = false,
  headerRight,
  defaultExpanded = true,
  forceExpandSeq,
  className = 'rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden',
  headerClassName = 'px-3.5 py-2.5 bg-slate-50/90 hover:bg-slate-100/80 transition-colors',
  bodyClassName = 'p-3.5 border-t border-slate-200/80',
  id,
  testId,
  children,
}) => {
  const fullKey = `${STORAGE_PREFIX}${storageKey}`;
  const { signal } = useCollapsibleGlobal();

  const [expanded, setExpanded] = useState<boolean>(() => {
    try {
      const saved = window.localStorage.getItem(fullKey);
      if (saved === '1') return true;
      if (saved === '0') return false;
    } catch {
      // ignore
    }
    return defaultExpanded;
  });

  useEffect(() => {
    if (!signal) return;
    setExpanded(signal.expanded);
    try {
      window.localStorage.setItem(fullKey, signal.expanded ? '1' : '0');
    } catch {
      // ignore
    }
  }, [signal, fullKey]);

  useEffect(() => {
    if (!forceExpandSeq) return;
    setExpanded(true);
    try {
      window.localStorage.setItem(fullKey, '1');
    } catch {
      // ignore
    }
  }, [forceExpandSeq, fullKey]);

  const handleToggle = () => {
    setExpanded((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(fullKey, next ? '1' : '0');
      } catch {
        // ignore
      }
      return next;
    });
  };

  return (
    <section id={id} data-testid={testId || `box-${storageKey}`} className={className}>
      <div
        role="button"
        tabIndex={0}
        aria-expanded={expanded}
        data-testid={`collapsible-toggle-${storageKey}`}
        onClick={handleToggle}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            handleToggle();
          }
        }}
        className={`flex flex-wrap items-center justify-between gap-2 cursor-pointer select-none text-xs ${headerClassName}`}
      >
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <span
            className="inline-flex items-center justify-center h-5 w-5 rounded border border-slate-300 bg-white text-slate-700 shrink-0"
            title={expanded ? 'بستن کشویی این باکس (▲)' : 'باز کردن کشویی این باکس (▼)'}
          >
            {expanded ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </span>

          {icon && <span className="shrink-0">{icon}</span>}

          <div className="font-extrabold text-slate-900">{title}</div>

          {(!expanded || alwaysShowSummary) && summaryPills && (
            <div
              data-testid={`collapsible-summary-${storageKey}`}
              className="flex flex-wrap items-center gap-1.5 text-[11px]"
              onClick={(e) => e.stopPropagation()}
            >
              {summaryPills}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
          {headerRight}
          <button
            type="button"
            onClick={handleToggle}
            className="h-6 px-2 rounded border border-slate-300 bg-white hover:bg-slate-50 text-[10px] font-bold text-slate-600 inline-flex items-center gap-1"
          >
            <span>{expanded ? 'بستن ▲' : 'باز کردن ▼'}</span>
          </button>
        </div>
      </div>

      {expanded && <div className={bodyClassName}>{children}</div>}
    </section>
  );
};
