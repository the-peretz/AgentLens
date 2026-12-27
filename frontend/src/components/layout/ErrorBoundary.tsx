import { Component, type ErrorInfo, type ReactNode } from "react";
import { ErrorState } from "../ui/ErrorState";

export interface ErrorBoundaryProps {
  children: ReactNode;
  /**
   * When true, renders the fallback as a full, independently-styled screen
   * (bg-surface/text-primary + min-h-screen) rather than an inline block —
   * for the outermost boundary, which has no surrounding shell to supply
   * those tokens if the chrome itself (Sidebar/Topbar) is what threw.
   */
  fullScreen?: boolean;
  /**
   * Clears a caught error whenever this value changes. Without it the boundary
   * LATCHES: `getDerivedStateFromError` sets `hasError` and nothing ever unsets
   * it, so because the inner boundary lives in a layout route that does not
   * remount between child routes, one page throw would leave every subsequent
   * route showing the fallback until a manual browser reload. Callers pass the
   * route path so navigating away recovers.
   */
  resetKey?: string;
}

interface ErrorBoundaryState {
  hasError: boolean;
}


export class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(
      "Unhandled render error caught by ErrorBoundary:",
      error,
      info,
    );
  }

  componentDidUpdate(prev: ErrorBoundaryProps) {
    if (this.state.hasError && prev.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false });
    }
  }

  render() {
    if (this.state.hasError) {
      const fallback = (
        <ErrorState
          label="Something went wrong"
          sub={
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="rounded-md border border-hairline px-2.5 py-1 text-[11px] font-medium text-muted hover:text-primary"
            >
              Reload the page
            </button>
          }
          className={this.props.fullScreen ? "flex-1" : undefined}
        />
      );
      if (this.props.fullScreen) {
        return (
          <div className="flex min-h-screen w-full items-center justify-center bg-surface text-primary">
            {fallback}
          </div>
        );
      }
      return fallback;
    }
    return this.props.children;
  }
}
