import type { Registration } from "./api";

/** A sign-up in progress, and the business from whose page the person came. */
export interface SavedRegistration extends Registration {
  business?: string;
}

// Kept for this tab only, so a reload does not lose the sign-up in progress.
const KEY = "registration";

export function loadRegistration(): SavedRegistration | null {
  const saved = sessionStorage.getItem(KEY);
  if (!saved) return null;
  const registration = JSON.parse(saved) as SavedRegistration;
  return new Date(registration.expires_at) > new Date() ? registration : null;
}

export function saveRegistration(registration: SavedRegistration | null) {
  if (registration) sessionStorage.setItem(KEY, JSON.stringify(registration));
  else sessionStorage.removeItem(KEY);
}
