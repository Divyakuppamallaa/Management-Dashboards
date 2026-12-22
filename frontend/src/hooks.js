import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

export function useData(path) {
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion(value => value + 1), []);
  const [result, setResult] = useState(null);
  const current = result?.path === path && result?.version === version ? result : null;

  useEffect(() => {
    if (!path) return undefined;
    const controller = new AbortController();
    api(path, { signal: controller.signal })
      .then(data => setResult({ path, version, data }))
      .catch(error => {
        if (!controller.signal.aborted) {
          setResult(previous => ({ path, version, error, data: previous?.path === path ? previous.data : undefined }));
        }
      });
    return () => controller.abort();
  }, [path, version]);

  return {
    data: result?.path === path ? result.data : undefined,
    error: current?.error,
    loading: Boolean(path && !current),
    reload,
  };
}

export function useAction({ successDuration = 0 } = {}) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const pending = useRef(false);
  useEffect(() => {
    if (!successDuration || !notice || notice.error) return undefined;
    const timer = setTimeout(() => setNotice(current => current === notice ? null : current), successDuration);
    return () => clearTimeout(timer);
  }, [notice, successDuration]);

  async function run(action, success) {
    if (pending.current) return false;
    pending.current = true;
    setBusy(true);
    setNotice(null);
    try {
      await action();
      if (success) setNotice({ text: success });
      return true;
    } catch (error) {
      setNotice({ text: error.message, error: true });
      return false;
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  return { busy, notice, run, clear: () => setNotice(null) };
}

export function formValues(form) {
  return Object.fromEntries([...new FormData(form)].map(([key, value]) => [key, value.trim() || null]));
}
