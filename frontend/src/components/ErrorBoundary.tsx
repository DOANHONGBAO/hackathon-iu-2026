import { Component, type ErrorInfo, type ReactNode } from 'react';

interface Props {
  children: ReactNode;
}
interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: '' };

  static getDerivedStateFromError(error: Error): State {
    return {
      hasError: true,
      message: error?.message || 'Đã xảy ra lỗi hiển thị không mong muốn.',
    };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('[SPaDe ErrorBoundary]', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-screen w-screen items-center justify-center bg-(--bg-canvas) p-6 text-(--text-primary)">
          <div className="w-full max-w-md rounded-lg border border-(--border-default) bg-(--bg-surface) p-5 shadow-sm space-y-3">
            <h2 className="text-sm font-semibold text-(--text-primary)">Giao diện gặp sự cố tạm thời</h2>
            <p className="rounded-md border border-(--status-err-bd) bg-(--status-err-bg) p-2.5 font-mono text-xs text-(--status-err) break-words">
              {this.state.message}
            </p>
            <button
              type="button"
              onClick={() => this.setState({ hasError: false, message: '' })}
              className="h-9 w-full rounded-md bg-(--accent) px-4 text-xs font-semibold text-white hover:bg-(--accent-hover) active:bg-(--accent-active) transition-colors cursor-pointer"
            >
              Khôi phục giao diện
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
