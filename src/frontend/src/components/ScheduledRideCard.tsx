import { CalendarClock, Copy, MapPin, X } from 'lucide-react';
import { useState } from 'react';

import type { RideSchedule } from '../lib/types';

/**
 * The arrival screen for a ride booked ahead.
 *
 * `DriverArrivingCard` is the wrong screen for this. It leads with a name, a
 * plate, a phone number and «7 phút» — none of which exists yet, because a
 * scheduled ride is dispatched near its pickup hour, not at booking time. On a
 * car booked for tomorrow that card is not a placeholder, it is a claim.
 *
 * So the hour takes the slot the driver had. It is the one thing the customer
 * needs to check, and the one thing that is actually known. The card says
 * plainly that a driver comes later rather than leaving a blank where one was —
 * a screen with nothing in the driver slot reads as something that failed.
 */
export function ScheduledRideCard({
  schedule,
  pickupAddress,
  carName,
  bookingCode,
  bookingCodeFull = null,
  isAppView = false,
  onCancelRide,
}: {
  schedule: RideSchedule;
  pickupAddress: string;
  carName: string;
  /** Readable reference — see `bookingRefOf`. Never the raw idempotency key. */
  bookingCode: string;
  /** The whole id, for copy and tooltip only. */
  bookingCodeFull?: string | null;
  isAppView?: boolean;
  onCancelRide: () => void;
}) {
  const [copied, setCopied] = useState(false);

  return (
    <div
      className={`rounded-2xl border border-[#b9dcdc] bg-white shadow-2xs ${
        isAppView ? 'p-3' : 'p-4'
      }`}
    >
      <div className="flex items-start gap-3">
        <span className="grid h-11 w-11 flex-none place-items-center rounded-xl bg-[#e2f4ea] text-[#106b45]">
          <CalendarClock size={22} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[12px] font-bold tracking-wide text-[#456669] uppercase">
            Xe đón lúc
          </p>
          <p className="text-xl leading-tight font-extrabold text-[#08383a]">
            {schedule.display}
          </p>
          <p className="mt-0.5 text-[12px] font-semibold text-[#456669]">
            Tài xế được điều gần giờ đón và báo lại cho anh chị.
          </p>
        </div>
      </div>

      <dl className="mt-3 space-y-1.5 border-t border-[#d3e9e9] pt-3 text-[13px]">
        <div className="flex items-start gap-2">
          <MapPin size={13} className="mt-0.5 flex-none text-[#186a6a]" />
          <dt className="sr-only">Điểm đón</dt>
          <dd className="min-w-0 flex-1 font-semibold text-[#08383a]">{pickupAddress}</dd>
        </div>
        <div className="flex items-center justify-between gap-2">
          <dt className="text-[#456669]">Hạng xe</dt>
          <dd className="font-bold text-[#08383a]">{carName}</dd>
        </div>
        <div className="flex items-center justify-between gap-2">
          <dt className="text-[#456669]">Mã chuyến</dt>
          <dd>
            <button
              type="button"
              onClick={() => {
                if (bookingCodeFull) void navigator.clipboard?.writeText(bookingCodeFull);
                setCopied(true);
                setTimeout(() => setCopied(false), 2000);
              }}
              title={bookingCodeFull ?? bookingCode}
              className="flex cursor-pointer items-center gap-1 font-mono font-bold text-[#186a6a] hover:underline"
            >
              {bookingCode}
              <Copy size={11} className="flex-none" />
            </button>
            {copied && (
              <span className="ml-1 text-[11px] font-semibold text-[#106b45]">Đã chép</span>
            )}
          </dd>
        </div>
      </dl>

      <button
        type="button"
        onClick={onCancelRide}
        className="mt-3 flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-[12px] font-bold text-[#a82a22] transition-colors hover:bg-[#fee2e2]"
      >
        <X size={12} /> Kết thúc gọi
      </button>
    </div>
  );
}
