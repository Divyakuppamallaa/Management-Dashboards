import { useId } from "react";
import { Search, RotateCcw } from "lucide-react";
import "./shared.css";

export function FilterBar({
  search = "",
  onSearchChange,
  searchLabel = "Search",
  searchPlaceholder = "Search records...",
  searchMaxLength = 200,
  filters = [],
  onClear,
  disabled = false,
  children,
}) {
  const id = useId();

  return (
    <div
      className="hf-filter-bar"
      role="group"
      aria-label="Record filters"
    >
      {onSearchChange && (
        <div className="hf-filter-field hf-filter-search">
          <label htmlFor={`${id}-search`}>
            {searchLabel}
          </label>
          <div className="hf-search-input">
            <Search size={16} aria-hidden="true" />
            <input
              id={`${id}-search`}
              type="search"
              maxLength={searchMaxLength}
              value={search}
              placeholder={searchPlaceholder}
              disabled={disabled}
              onChange={(event) =>
                onSearchChange(event.target.value)
              }
            />
          </div>
        </div>
      )}

      {filters.map((filter) => (
        <div
          className="hf-filter-field"
          key={filter.name}
        >
          <label htmlFor={`${id}-${filter.name}`}>
            {filter.label}
          </label>
          <select
            id={`${id}-${filter.name}`}
            value={filter.value ?? ""}
            disabled={disabled || filter.disabled}
            onChange={(event) =>
              filter.onChange(event.target.value)
            }
          >
            {filter.options.map((option) => (
              <option
                key={option.value}
                value={option.value}
              >
                {option.label}
              </option>
            ))}
          </select>
        </div>
      ))}

      {onClear && (
        <button
          type="button"
          className="hf-filter-clear"
          disabled={disabled}
          onClick={onClear}
        >
          <RotateCcw size={16} aria-hidden="true" />
          Clear filters
        </button>
      )}

      {children}
    </div>
  );
}

export default FilterBar;
