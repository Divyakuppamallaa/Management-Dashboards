import { useEffect, useState } from "react";
import { api } from "../api";

const pageSize = 20;

function workspaceRequirementPage(rows, { search, status, sort, page }) {
  const term = search.trim().toLowerCase();
  const matching = rows.filter(row => {
    if (status && row.status !== status) return false;
    const text = Object.entries(row)
      .filter(([key, value]) => typeof value === "string"
        && !key.endsWith("Id") && !["notes", "id", "createdAt", "updatedAt"].includes(key))
      .map(([, value]) => value.toLowerCase())
      .join(" ");
    return text.includes(term);
  });
  const byId = (a, b) => a.id.localeCompare(b.id);
  if (sort === "oldest") matching.sort((a, b) => a.createdAt.localeCompare(b.createdAt) || byId(a, b));
  if (sort === "name") matching.sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || byId(a, b));
  const total = matching.length;
  const currentPage = Math.min(page, Math.max(1, Math.ceil(total / pageSize)));
  const start = (currentPage - 1) * pageSize;
  return { items: matching.slice(start, start + pageSize), page: currentPage, pageSize, total };
}

export function useRecordList(collection, { search, status, source, followup, date, sort, page, kanban, revision, refreshing, workspaceRows }) {
  const limit = kanban ? 100 : pageSize;
  const query = new URLSearchParams({ q: search.trim(), status, sort, limit });
  if (source) query.set("source", source);
  if (followup) { query.set("followup", followup); query.set("as_of", date); }
  const path = refreshing ? null : `/api/${collection}/?${query}`;
  const requestedPage = kanban ? 1 : page;
  const [result, setResult] = useState(null);
  const current = result?.path === path && result.page === requestedPage && result.revision === revision ? result : null;

  useEffect(() => {
    if (!path) return undefined;
    const controller = new AbortController();
    const options = { signal: controller.signal };
    async function load() {
      try {
        let first = await api(`${path}&page=${requestedPage}`, options);
        const lastPage = Math.max(1, Math.ceil(first.total / first.pageSize));
        if (requestedPage > lastPage) first = await api(`${path}&page=${lastPage}`, options);
        const items = [...first.items];
        if (kanban) {
          for (let next = 2; (next - 1) * first.pageSize < first.total; next += 1) {
            const response = await api(`${path}&page=${next}`, options);
            items.push(...response.items);
          }
        }
        if (!controller.signal.aborted) setResult({ path, page: requestedPage, revision, data: { ...first, items } });
      } catch (error) {
        if (!controller.signal.aborted) setResult({ path, page: requestedPage, revision, error });
      }
    }
    load();
    return () => controller.abort();
  }, [path, requestedPage, kanban, revision]);

  // Older requirement response models reject the approval metadata present in workspace records.
  if (collection === "requirements" && current?.error?.status === 500
    && workspaceRows.some(row => Object.hasOwn(row, "approvedById"))) {
    return { data: workspaceRequirementPage(workspaceRows, { search, status, sort, page }), loading: false };
  }
  return { data: current?.data, error: current?.error, loading: !current };
}
