import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface State {
  hasError: boolean;
  errorMsg: string;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, errorMsg: '' };
  }

  static getDerivedStateFromError(err: Error): State {
    return { hasError: true, errorMsg: err?.message || 'خطای غیرمنتظره در نمایش رابط کاربری' };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error('SILVER-FILTER-PRIORITY ErrorBoundary caught:', error, info);
  }

  handleReset = () => {
    this.setState({ hasError: false, errorMsg: '' });
    window.location.reload();
  };

  render() {
    if (this.state.hasError) {
      return (
        <div
          dir="rtl"
          className="min-h-screen bg-[#F8FAFC] text-slate-900 flex items-center justify-center p-6"
        >
          <div className="max-w-lg w-full bg-white border border-red-200 rounded-xl p-6 shadow-md space-y-4">
            <div className="flex items-center gap-2.5 text-red-600">
              <AlertTriangle className="w-6 h-6 shrink-0" />
              <h2 className="text-base font-bold">محافظ ErrorBoundary فعال شد</h2>
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">
              هنگام رندر صفحه خطایی رخ داد؛ داده‌های دیتابیس Parquet کاملاً سالم هستند.
            </p>
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-xs text-red-700 ltr-num overflow-x-auto">
              {this.state.errorMsg}
            </div>
            <button
              onClick={this.handleReset}
              className="w-full py-2 px-4 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs flex items-center justify-center gap-2 transition"
            >
              <RotateCcw className="w-4 h-4" />
              بارگذاری مجدد برنامه
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
