import { useSyncExternalStore } from "react";

/** A small value kept in this browser and shared by every component and open tab. */
export function persisted<T>(key: string, empty: T, valid: (v: unknown) => v is T) {
  let cache: { raw: string | null; value: T } | null = null;
  const listeners = new Set<() => void>();

  const read = (): T => {
    let raw: string | null = null;
    try {
      raw = localStorage.getItem(key);
    } catch {
      return cache?.value ?? empty; // storage blocked: keep it for this visit only
    }
    if (cache && cache.raw === raw) return cache.value;
    let value = empty;
    try {
      const parsed: unknown = raw ? JSON.parse(raw) : empty;
      if (valid(parsed)) value = parsed;
    } catch {
      // Damaged data is treated as empty.
    }
    cache = { raw, value };
    return value;
  };

  const write = (value: T) => {
    const raw = JSON.stringify(value);
    try {
      localStorage.setItem(key, raw);
      cache = { raw, value };
    } catch {
      cache = { raw: null, value };
    }
    listeners.forEach((fn) => fn());
  };

  const subscribe = (fn: () => void) => {
    const onStorage = (e: StorageEvent) => e.key === key && fn();
    listeners.add(fn);
    window.addEventListener("storage", onStorage);
    return () => {
      listeners.delete(fn);
      window.removeEventListener("storage", onStorage);
    };
  };

  return { read, write, use: () => useSyncExternalStore(subscribe, read) };
}
