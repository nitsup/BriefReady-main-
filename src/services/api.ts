interface ApiConfig {
  baseUrl: string | null;
}

export function getApiConfig(): ApiConfig {
  const baseUrl = import.meta.env.VITE_API_BASE_URL?.trim();

  return {
    baseUrl: baseUrl ? baseUrl.replace(/\/+$/, "") : null,
  };
}
