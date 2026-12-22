import { CircleAlert, RefreshCw } from "lucide-react";
import "./shared.css";

export function ErrorState({
  title = "Unable to load records",
  message = "Something went wrong. Please try again.",
  onRetry,
  retryLabel = "Try again",
  disabled = false,
  compact = false,
}) {
  return (
    <div
      className={`hf-error-state${compact ? " hf-error-compact" : ""}`}
    >
      <div className="hf-error-icon">
        <CircleAlert
          size={compact ? 22 : 30}
          aria-hidden="true"
        />
      </div>

      <div className="hf-error-content" role="alert">
        <p className="hf-error-title">{title}</p>
        <p className="hf-error-message">{message}</p>
      </div>

      {onRetry && (
        <button
          type="button"
          className="hf-error-retry"
          onClick={onRetry}
          disabled={disabled}
        >
          <RefreshCw size={16} aria-hidden="true" />
          {retryLabel}
        </button>
      )}
    </div>
  );
}

export default ErrorState;
