/** Prices and durations of services, as people read them. */
import { WITHOUT_CENTS } from "./options";

/** "UAH 12,500.00", as in our emails. Browsers disagree on which currencies have cents. */
export function formatPrice(price: string, currency: string): string {
  if (Number(price) === 0) return "Free";
  const digits = WITHOUT_CENTS.includes(currency) ? 0 : 2;
  return `${currency} ${Number(price).toLocaleString("en-GB", {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  })}`;
}

export const priceToPay = (price: string, currency: string) =>
  formatPrice(price, currency) + (Number(price) === 0 ? "" : ", paid at the business");

export function formatDuration(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  return [hours && `${hours} h`, minutes % 60 && `${minutes % 60} min`].filter(Boolean).join(" ");
}
