import type { Registration } from "./api";

// Kept for this tab only, so a reload does not lose the sign-up in progress.
const KEY = "registration";

export function loadRegistration(): Registration | null {
  const saved = sessionStorage.getItem(KEY);
  if (!saved) return null;
  const registration = JSON.parse(saved) as Registration;
  return new Date(registration.expires_at) > new Date() ? registration : null;
}

export function saveRegistration(registration: Registration | null) {
  if (registration) sessionStorage.setItem(KEY, JSON.stringify(registration));
  else sessionStorage.removeItem(KEY);
}
