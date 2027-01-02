/** Prices and durations of services, as people read them. */

export const formatPrice = (price: string, currency: string) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency }).format(Number(price));

export function formatDuration(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  return [hours && `${hours} h`, minutes % 60 && `${minutes % 60} min`].filter(Boolean).join(" ");
}
