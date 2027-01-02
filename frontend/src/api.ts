/** HTTP client for the Django API, and the calls of the users/ app. For vendors/ see vendorsApi.ts. */

const BASE = "/api/v1";
const REFRESH_KEY = "refresh_token";

export interface User {
  id: string;
  email: string;
  phone_number: string | null;
  first_name: string;
  last_name: string;
  full_name: string;
  avatar: string | null;
  timezone: string;
  language: string;
  wants_review_emails: boolean;
  is_email_verified: boolean;
  is_phone_verified: boolean;
  terms_accepted_at: string | null;
  terms_version: string;
  created_at: string;
}

/** An SMS or email that was just sent, if the backend runs with DEMO_MESSAGES. */
export interface DemoMessage {
  text: string;
  link: string | null;
}

export interface Registration {
  registration_id: string;
  status: "awaiting_phone" | "awaiting_email" | "completed";
  email: string;
  phone_number: string; // masked by the backend
  phone_code_expires_at: string | null;
  expires_at: string;
  demo_message?: DemoMessage | null;
}

export interface RegisterInput {
  email: string;
  phone_number: string;
  first_name: string;
  last_name: string;
  password: string;
  password_confirm: string;
  terms_accepted: boolean;
  language: string;
  timezone: string;
}

export type ProfileInput = Pick<
  User,
  "first_name" | "last_name" | "timezone" | "language" | "wants_review_emails"
>;

/** Something recorded in the history. See audit/ in the backend. */
export interface AuditEvent {
  id: string;
  created_at: string;
  action: string;
  actor_name: string | null; // null: the platform itself
  target_name: string | null;
  details: Record<string, unknown>;
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface TwoFactorSetup {
  secret: string;
  url: string;
  qr_code: string; // an image as a data: URL
}

export interface NewPasswordInput {
  new_password: string;
  new_password_confirm: string;
}

export interface Tokens {
  access: string;
  refresh: string;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number, // 0: the server could not be reached
    readonly code = "",
    /** Validation messages by field name; nested fields look like "intervals.0.end_time". */
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

// --- Tokens --------------------------------------------------------------- //
// The short-lived access token stays in memory. The refresh token is kept in
// localStorage so that a page reload does not log the user out.
let access: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onSessionExpired = () => {};

export const setSessionExpiredHandler = (handler: () => void) => {
  onSessionExpired = handler;
};

export const hasSession = () => localStorage.getItem(REFRESH_KEY) !== null;

export function storeTokens(tokens: Tokens) {
  access = tokens.access;
  localStorage.setItem(REFRESH_KEY, tokens.refresh);
}

export function clearTokens() {
  access = null;
  localStorage.removeItem(REFRESH_KEY);
}

/** True if the token has expired or will within a minute. */
function expiresSoon(token: string): boolean {
  try {
    const payload = (token.split(".")[1] ?? "").replace(/-/g, "+").replace(/_/g, "/");
    return JSON.parse(atob(payload)).exp * 1000 < Date.now() + 60_000;
  } catch {
    return false; // unreadable token: let the server decide
  }
}

/** Get a new access token. Returns false if the session is over. */
async function refreshAccess(): Promise<boolean> {
  const refresh = localStorage.getItem(REFRESH_KEY);
  if (!refresh) return false;
  try {
    const data = await send<Partial<Tokens>>("/auth/token/refresh/", { method: "POST", json: { refresh } });
    // The user may have logged out, or in as someone else, in the meantime.
    if (localStorage.getItem(REFRESH_KEY) !== refresh || !data.access) return false;
    storeTokens({ access: data.access, refresh: data.refresh ?? refresh });
    return true;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return false;
    throw error; // network or server trouble: keep the session
  }
}

// --- Requests -------------------------------------------------------------- //
interface Options {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  json?: unknown;
  form?: FormData;
}

/** Flattens DRF validation errors, which mirror the shape of the request, into `fields`. */
function collectErrors(value: unknown, path: string, fields: Record<string, string>) {
  if (Array.isArray(value) && value.every((item) => typeof item === "string")) {
    if (value.length > 0) fields[path] = value.join(" ");
  } else if (value && typeof value === "object") {
    for (const [key, item] of Object.entries(value)) {
      collectErrors(item, path ? `${path}.${key}` : key, fields);
    }
  } else {
    fields[path] = String(value);
  }
}

function toApiError(status: number, body: unknown): ApiError {
  // Django's own 404 texts name models or are HTML pages; those with a code are meant for people.
  if (status === 404 && !(body && typeof body === "object" && "code" in body)) {
    return new ApiError("This does not exist, or you do not have access to it.", 404);
  }
  if (body && typeof body === "object") {
    const data = body as Record<string, unknown>;
    if (typeof data.detail === "string") {
      return new ApiError(data.detail, status, typeof data.code === "string" ? data.code : "");
    }
    const fields: Record<string, string> = {};
    collectErrors(data, "", fields);
    if (Object.keys(fields).length > 0) {
      return new ApiError(
        fields.non_field_errors ?? "Please correct the highlighted fields.", status, "", fields,
      );
    }
  }
  return new ApiError(
    status >= 500 ? "The server is unavailable. Please try again later." : "Something went wrong.",
    status,
  );
}

/** A request without logging in. */
export async function send<T>(path: string, options: Options = {}, token?: string | null): Promise<T> {
  // The interface is in English, so ask Django for English messages too.
  const headers: Record<string, string> = { Accept: "application/json", "Accept-Language": "en" };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.json !== undefined) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method: options.method ?? "GET",
      headers,
      body: options.form ?? (options.json === undefined ? undefined : JSON.stringify(options.json)),
    });
  } catch {
    throw new ApiError("Cannot reach the server. Check your connection.", 0);
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw toApiError(response.status, body);
  return body as T;
}

/** Like send(), for logged-in users: renews an expired access token and retries once. */
export async function sendAuthed<T>(path: string, options: Options = {}): Promise<T> {
  if (access) {
    try {
      return await send<T>(path, options, access);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) throw error;
    }
  }
  // Parallel requests share a single refresh.
  refreshing ??= refreshAccess().finally(() => {
    refreshing = null;
  });
  if (!(await refreshing)) {
    onSessionExpired();
    throw new ApiError("Your session has expired. Please log in again.", 401);
  }
  return send<T>(path, options, access);
}

const post = <T>(path: string, json: unknown) => send<T>(path, { method: "POST", json });

export const api = {
  register: (input: RegisterInput) => post<Registration>("/auth/register/", input),
  /** `business`: id of the one to whose page the link in the email leads back. */
  verifyPhone: (registration_id: string, code: string, business?: string) =>
    post<Registration>("/auth/register/verify-phone/", { registration_id, code, business }),
  resendCode: (registration_id: string) =>
    post<Registration>("/auth/register/resend-code/", { registration_id }),
  resendEmail: (registration_id: string, business?: string) =>
    post<Registration>("/auth/register/resend-email/", { registration_id, business }),
  /** `password` is the one chosen when signing up. */
  confirmEmail: (token: string, password: string) =>
    post<Tokens & { user: User }>("/auth/register/confirm-email/", { token, password }),

  /** Fails with the code "two_factor_required" if the account also needs `code`. */
  login: (email: string, password: string, code: string) =>
    post<Tokens>("/auth/token/", { email, password, code }),
  /** Ends every session of the user, including this one. */
  logoutAll: () => sendAuthed<null>("/auth/logout-all/", { method: "POST" }),
  requestPasswordReset: (email: string) =>
    post<{ detail: string; demo_message: DemoMessage | null }>("/auth/password/reset/", { email }),
  resetPassword: (input: NewPasswordInput & { uid: string; token: string }) =>
    post<{ detail: string }>("/auth/password/reset/confirm/", input),
  /** Ends all sessions; the returned tokens start a new one here. */
  changePassword: (input: NewPasswordInput & { current_password: string }) =>
    sendAuthed<Tokens>("/auth/password/change/", { method: "POST", json: input }),
  twoFactor: () => sendAuthed<{ enabled: boolean; recovery_codes_left: number }>("/auth/two-factor/"),
  setUpTwoFactor: (password: string) =>
    sendAuthed<TwoFactorSetup>("/auth/two-factor/setup/", { method: "POST", json: { password } }),
  enableTwoFactor: (code: string) =>
    sendAuthed<{ recovery_codes: string[] }>("/auth/two-factor/enable/", { method: "POST", json: { code } }),
  disableTwoFactor: (password: string, code: string) =>
    sendAuthed<null>("/auth/two-factor/disable/", { method: "POST", json: { password, code } }),
  renewRecoveryCodes: (password: string, code: string) =>
    sendAuthed<{ recovery_codes: string[] }>(
      "/auth/two-factor/recovery-codes/", { method: "POST", json: { password, code } },
    ),
  activity: (page: number) => sendAuthed<Page<AuditEvent>>(`/auth/me/activity/?page=${page}`),
  exportAccount: () => sendAuthed<unknown>("/auth/me/export/", { method: "POST" }),
  me: () => sendAuthed<User>("/auth/me/"),
  updateMe: (input: ProfileInput) => sendAuthed<User>("/auth/me/", { method: "PATCH", json: input }),
  changeEmail: (email: string, password: string) =>
    sendAuthed<DemoMessage | null>("/auth/me/email/", { method: "POST", json: { email, password } }),
  confirmNewEmail: (code: string) =>
    sendAuthed<User>("/auth/me/email/confirm/", { method: "POST", json: { code } }),
  changePhone: (phone_number: string, password: string) =>
    sendAuthed<DemoMessage | null>("/auth/me/phone/", { method: "POST", json: { phone_number, password } }),
  confirmNewPhone: (code: string) =>
    sendAuthed<User>("/auth/me/phone/confirm/", { method: "POST", json: { code } }),
  uploadAvatar: async (file: File) => {
    if (file.size > 10 * 1024 * 1024) { // as in users/services/avatar.py
      throw new ApiError("The photo is too large. The limit is 10 MB.", 0);
    }
    // Read the photo first: if the browser cannot read it, fetch() fails with
    // the same error as when the server is down.
    let data: ArrayBuffer;
    try {
      data = await file.arrayBuffer();
    } catch {
      throw new ApiError(
        "The browser could not read this photo. Copy it to another folder, such as Downloads, and choose it again.", 0,
      );
    }
    // Sending a large photo with an expired token stalls for several seconds
    // before the 401 arrives. Dropping the token makes sendAuthed() renew it first.
    if (access && expiresSoon(access)) access = null;
    const form = new FormData();
    form.append("avatar", new File([data], file.name, { type: file.type }));
    return sendAuthed<User>("/auth/me/", { method: "PATCH", form });
  },
  removeAvatar: () => sendAuthed<User>("/auth/me/", { method: "PATCH", json: { avatar: null } }),
  deleteAccount: (password: string) =>
    sendAuthed<null>("/auth/me/delete/", { method: "POST", json: { password } }),
};
