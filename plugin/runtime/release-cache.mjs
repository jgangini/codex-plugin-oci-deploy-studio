import { addAbortListener } from "node:events";

export function sharedCache(ttl, now) {
  const values = new Map();
  const pending = new Map();

  return function get(key, load) {
    const hit = values.get(key);
    if (hit?.expires > now()) return Promise.resolve(hit.value);
    if (pending.has(key)) return pending.get(key);
    const result = Promise.resolve().then(load).then(value => {
      values.delete(key);
      values.set(key, { value, expires: now() + ttl });
      if (values.size > 64) values.delete(values.keys().next().value);
      return value;
    }).finally(() => pending.delete(key));
    pending.set(key, result);
    return result;
  };
}

export async function waitForSource(pending, signal) {
  if (!signal) return pending;
  const { promise, reject } = Promise.withResolvers();
  const abort = addAbortListener(signal, () => reject(signal.reason));
  try { return await Promise.race([pending, promise]); }
  finally { abort[Symbol.dispose](); }
}
