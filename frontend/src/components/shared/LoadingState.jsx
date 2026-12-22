import { LoaderCircle } from "lucide-react";
import "./shared.css";

export function LoadingState({
  message = "Loading records...",
  description,
  compact = false,
}) {
  return (
    <div
      className={`hf-loading-state${compact ? " hf-loading-compact" : ""}`}
      role="status"
      aria-live="polite"
      aria-atomic="true"
    >
      <LoaderCircle
        className="hf-loading-spinner"
        size={compact ? 20 : 32}
        aria-hidden="true"
      />

      <div className="hf-loading-content">
        <span className="hf-loading-message">
          {message}
        </span>

        {description && (
          <span className="hf-loading-description">
            {description}
          </span>
        )}
      </div>
    </div>
  );
}

export default LoadingState;
