import { ChevronLeft, ChevronRight } from "lucide-react";
import "./shared.css";

export function Pagination({
  page = 1,
  totalPages = 1,
  onPageChange,
  disabled = false,
  showSinglePage = false,
  numbered = false,
  total,
  pageSize,
  pages,
  itemLabel = "records",
  label = "Record pages",
}) {
  const lastPage = Math.max(1, totalPages);
  const currentPage = Math.min(Math.max(1, page), lastPage);

  if (lastPage <= 1 && !showSinglePage) {
    return null;
  }

  const pageNumbers = [...new Set(
    pages ?? [
      1,
      currentPage - 1,
      currentPage,
      currentPage + 1,
      lastPage,
    ]
  )].filter(number => number >= 1 && number <= lastPage)
    .sort((a, b) => a - b);

  const showRange = total > 0 && pageSize > 0;
  const firstRecord = (currentPage - 1) * pageSize + 1;
  const lastRecord = Math.min(currentPage * pageSize, total);

  return (
    <nav className="hf-pagination" aria-label={label}>
      <button
        type="button"
        className="hf-pagination-button"
        disabled={disabled || currentPage <= 1}
        onClick={() => onPageChange(currentPage - 1)}
      >
        <ChevronLeft size={16} aria-hidden="true" />
        Previous
      </button>

      <span className="hf-pagination-info" role="status">
        Page {currentPage} of {lastPage}
        {showRange && (
          <> | Showing {firstRecord}-{lastRecord} of {total} {itemLabel}</>
        )}
      </span>

      {numbered && (
        <div className="hf-pagination-numbers">
          {pageNumbers.map(number => (
            <button
              key={number}
              type="button"
              className={`hf-pagination-button${number === currentPage ? " hf-pagination-active" : ""}`}
              aria-label={`Page ${number}`}
              aria-current={number === currentPage ? "page" : undefined}
              disabled={disabled}
              onClick={() => onPageChange(number)}
            >
              {number}
            </button>
          ))}
        </div>
      )}

      <button
        type="button"
        className="hf-pagination-button"
        disabled={disabled || currentPage >= lastPage}
        onClick={() => onPageChange(currentPage + 1)}
      >
        Next
        <ChevronRight size={16} aria-hidden="true" />
      </button>
    </nav>
  );
}

export default Pagination;
