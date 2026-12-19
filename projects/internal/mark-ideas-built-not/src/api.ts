export interface Greeting {
  message: string;
}

export async function fetchGreeting(name: string, signal?: AbortSignal): Promise<Greeting> {
  const res = await fetch(`/api/greeting?name=${encodeURIComponent(name)}`, { signal });
  if (!res.ok) {
    throw new Error(`API error ${res.status}`);
  }
  return (await res.json()) as Greeting;
}
