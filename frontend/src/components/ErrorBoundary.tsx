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
        <div className="flex h-screen w-screen items-center justify-center bg-[#F4F4F5] p-6 text-[#09090B]">
          <div className="w-full max-w-md rounded-lg border border-[#E4E4E7] bg-white p-5 shadow-sm space-y-3">
            <h2 className="text-sm font-semibold">Giao diện gặp sự cố tạm thời</h2>
            <p className="rounded-md border border-[#E4E4E7] bg-[#FAFAFA] p-2.5 font-mono text-xs text-[#DC2626] break-words">
              {this.state.message}
            </p>
            <button
              type="button"
              onClick={() => this.setState({ hasError: false, message: '' })}
              className="h-9 w-full rounded-md bg-[#18181B] px-4 text-xs font-semibold text-white hover:bg-[#27272A] cursor-pointer"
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
