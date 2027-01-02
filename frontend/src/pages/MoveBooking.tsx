import type { MoveInput, MyBooking, TimeSource, VendorBooking } from "../bookingsApi";
import { dayInZone, formatInZone } from "../time";
import { LoadStatus, useLoad } from "../ui";
import { vendorsApi } from "../vendorsApi";
import { TimePicker } from "./TimePicker";

/** Choosing another time for a booking, which keeps the present one until the new one is saved. */
export function MoveBooking<T extends MyBooking | VendorBooking>({
  booking, vendorId, times, onlyMemberId, notice, move, onMoved, onClose,
}: {
  booking: T;
  vendorId: string;
  times: TimeSource;
  /** Staff cannot give their bookings to others. */
  onlyMemberId?: string;
  /** Who will be told. */
  notice: string;
  move: (input: MoveInput) => Promise<T>;
  onMoved: (booking: T) => void;
  onClose: () => void;
}) {
  const { data: vendor, error, reload } = useLoad(() => vendorsApi.publicPage(vendorId));
  if (!vendor) return <LoadStatus error={error} reload={reload} />;

  const close = (
    <div className="actions">
      <button type="button" className="secondary" onClick={onClose}>Keep the present time</button>
    </div>
  );
  const service = vendor.services.find(({ id }) => id === booking.service_id);
  const providers = vendor.staff.filter(({ id }) =>
    service?.provider_ids.includes(id) && (!onlyMemberId || id === onlyMemberId));
  if (providers.length === 0) {
    return (
      <>
        <p role="status">This service can no longer be booked, so the booking cannot be moved.</p>
        {close}
      </>
    );
  }
  // Two people may have the same name: then the customer chooses.
  const [same, another] = providers.filter(({ full_name }) => full_name === booking.provider_name);
  return (
    <div className="free-times">
      <TimePicker vendor={vendor} times={times} providers={providers} anyone={!onlyMemberId}
        initial={{
          personId: onlyMemberId ?? (same && !another ? same.id : ""),
          date: dayInZone(booking.starts_at, vendor.timezone),
        }}>
        {({ starts_at, provider_id, personName }, { pending, save }) => (
          <>
            <p>
              Move from {formatInZone(booking.starts_at, vendor.timezone)} to{" "}
              <strong>{formatInZone(starts_at, vendor.timezone)}</strong> with {personName}.
              The price stays the same.
            </p>
            <p className="muted">{notice}</p>
            <div className="actions">
              <button disabled={pending} onClick={() => save(async () => onMoved(await move({ starts_at, provider_id })))}>
                {pending ? "Moving…" : "Move booking"}
              </button>
            </div>
          </>
        )}
      </TimePicker>
      {close}
    </div>
  );
}
