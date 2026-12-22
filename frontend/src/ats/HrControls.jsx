import { ErrorState } from "../components/shared/ErrorState";
import { LoadingState } from "../components/shared/LoadingState";
import { useEffect, useId, useRef, useState } from "react";
import { ChevronDown, Check } from "lucide-react";

export function LoadStatus({ source, label }) {
  if (source.loading) return <LoadingState message={`Loading ${label}...`} compact />;
  if (source.error) return (
    <ErrorState
      title={`Unable to load ${label}`}
      message={source.error.message}
      onRetry={source.reload}
      compact
    />
  );
  return null;
}

export function Dropdown({ label, value, options, onChange, searchable = false, disabled = false }) {
  const id = useId();
  const trigger = useRef(null);
  const list = useRef(null);
  const search = useRef(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const selected = options.find(option => option.value === value);
  const results = options.filter(option => option.label.toLowerCase().includes(query.trim().toLowerCase()));

  useEffect(() => {
    if (open) (searchable ? search : list).current?.focus();
  }, [open, searchable]);

  function show() {
    setActive(Math.max(0, options.findIndex(option => option.value === value)));
    setQuery("");
    setOpen(true);
  }

  function close() {
    setOpen(false);
    trigger.current?.focus();
  }

  function choose(option) {
    onChange(option.value);
    close();
  }

  function handleKeys(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if (["ArrowDown", "ArrowUp"].includes(event.key) && results.length) {
      event.preventDefault();
      const index = (active + (event.key === "ArrowDown" ? 1 : -1) + results.length) % results.length;
      setActive(index);
      list.current?.children[index]?.scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (results[active]) choose(results[active]);
    }
  }

  const activeId = results[active] ? `${id}-option-${active}` : undefined;
  return <div className="hr-dropdown" onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
  }}>
    <span id={`${id}-label`}>{label}</span>
    <button ref={trigger} type="button" className="crm-secondary hr-select" disabled={disabled}
      aria-haspopup="listbox" aria-expanded={open} aria-labelledby={`${id}-label ${id}-value`}
      aria-controls={open ? `${id}-list` : undefined} onClick={() => open ? close() : show()}
      onKeyDown={event => { if (event.key === "ArrowDown" && !open) { event.preventDefault(); show(); } }}>
      <span id={`${id}-value`}>{selected?.label || value || "Select"}</span><ChevronDown size={16} aria-hidden="true" />
    </button>
    {open && <div className="hr-dropdown-panel" onKeyDown={handleKeys}>
      {searchable && <input ref={search} role="combobox" aria-autocomplete="list" aria-expanded="true"
        aria-controls={`${id}-list`} aria-activedescendant={activeId} aria-label={`Search ${label.toLowerCase()}`}
        placeholder={`Search ${label.toLowerCase()}…`} value={query}
        onChange={event => { setQuery(event.target.value); setActive(0); }} />}
      <div ref={list} id={`${id}-list`} role="listbox" aria-labelledby={`${id}-label`} tabIndex={searchable ? -1 : 0}
        aria-activedescendant={searchable ? undefined : activeId}>
        {results.map((option, index) => <div key={option.value} id={`${id}-option-${index}`} role="option"
          data-active={active === index} aria-selected={option.value === value} onMouseMove={() => setActive(index)}
          onMouseDown={event => event.preventDefault()} onClick={() => choose(option)}>
          {option.label}{option.value === value && <Check size={16} aria-hidden="true" />}
        </div>)}
      </div>
      {!results.length && <p role="status">No matching options.</p>}
    </div>}
  </div>;
}
