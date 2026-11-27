import { Component, type ErrorInfo, type ReactNode } from "react";
import { readStoredLocale, translate } from "../i18n";

type Props = {
  children: ReactNode;
  /** Optional heading override (e.g. the page name). */
  title?: string;
  /**
   * When this value changes the boundary clears its error, so navigating to
   * another route recovers without a full reload.
   */
  resetKey?: unknown;
  /** True for the outermost boundary, which owns the whole viewport. */
  fullScreen?: boolean;
};

type State = { error: Error | null };

/**
 * Keeps one broken subtree from taking down the whole app.
 *
 * Two instances are used: one around the routed page area (a crashing page
 * leaves the sidebar usable) and the outermost one in `App` as a last resort.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("UI section crashed:", error, info.componentStack);
  }

  componentDidUpdate(prevProps: Props) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }

  private reload = () => {
    this.setState({ error: null });
    if (typeof window !== "undefined") {
      window.location.reload();
    }
  };

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;

    const locale = readStoredLocale();
    return (
      <div
        className={
          this.props.fullScreen
            ? "flex min-h-screen items-center justify-center p-8"
            : "flex flex-1 items-center justify-center p-8"
        }
      >
        <div className="card max-w-lg w-full p-6">
          <h2 className="text-base font-semibold text-foreground">
            {this.props.title ?? translate("errors.sectionCrashed", locale)}
          </h2>
          <p className="mt-2 text-sm text-muted">
            {translate("errors.sectionCrashedHint", locale)}
          </p>
          <pre className="mt-3 max-h-40 overflow-auto whitespace-pre-wrap rounded-control bg-card-elevated p-3 text-xs text-foreground-muted">
            {error.message}
          </pre>
          <button type="button" className="btn mt-4" onClick={this.reload}>
            {translate("errors.reloadApp", locale)}
          </button>
        </div>
      </div>
    );
  }
}
