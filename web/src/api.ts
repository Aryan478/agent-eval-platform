async function request<T>(url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, body === undefined ? {} : { method: "POST", body: JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok) throw new Error((data as { error?: string }).error ?? "Request failed");
  return data as T;
}
export const get = <T,>(url: string) => request<T>(url);
export const post = <T,>(url: string, body: unknown) => request<T>(url, body);
export const pct = (x: number) => `${Math.round(x * 100)}%`;
