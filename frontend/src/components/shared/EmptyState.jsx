import { Inbox } from "lucide-react";
import "./shared.css";

export function EmptyState({
  title = "No records found",
  description,
  icon: Icon = Inbox,
  actionLabel,
  onAction,
  compact = false,
}) {
  return (
    <div
      className={`hf-empty-state${compact ? " hf-empty-compact" : ""}`}
    >
      <div className="hf-empty-icon">
        <Icon size={compact ? 22 : 30} aria-hidden="true" />
      </div>

      <div role="status" className="hf-empty-content">
        <p className="hf-empty-title">{title}</p>

        {description && (
          <p className="hf-empty-description">
            {description}
          </p>
        )}
      </div>

      {actionLabel && onAction && (
        <button
          type="button"
          className="hf-empty-action"
          onClick={onAction}
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}

export default EmptyState;
