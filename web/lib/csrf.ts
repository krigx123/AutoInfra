/** Sent on every state-changing browser request: the API refuses cookie-authenticated changes without it. */
export const CSRF_HEADERS = { "X-Requested-With": "AutoInfra" } as const;
