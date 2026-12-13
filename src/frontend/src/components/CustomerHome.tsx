import React from 'react'
import { RotateCcw } from 'lucide-react'

import type { TripRow } from '../live/home-view-model'
import { VoiceOrb } from './VoiceOrb'

interface CustomerHomeProps {
  trips: TripRow[]
  loading: boolean
  onStartCall: () => void
  /** Opens a call and says this route back into the conversation. */
  onRepeat: (utterance: string) => void
}

/**
 * The customer's home — «Một nút», the approved direction
 * (`direction-approved.md`, 2026-08-23).
 *
 * The call button is the only thing in the middle of the frame, and the copy
 * around it was cut to a heading and one line: everything else it used to say
 * («ViOla đọc lại địa chỉ…», «nghe không rõ sẽ chuyển tổng đài viên») is
 * already on the landing screen the customer passed through to get here.
 * Repeating it turns reassurance into wallpaper.
 *
 * The foot holds three rides and no more. Three is what fits under the orb
 * without the orb losing the centre — the screen is a door, not a dashboard.
 */
export const CustomerHome: React.FC<CustomerHomeProps> = ({
  trips,
  loading,
  onStartCall,
  onRepeat,
}) => {
  return (
    <div
      id="home-device-frame"
      className="flex h-[856px] w-full max-w-[1280px] flex-col overflow-hidden rounded-[28px] border-2 border-[#b9dcdc] bg-[#f2fbfb] shadow-[0_24px_70px_rgba(8,56,58,0.16)] select-none"
    >
      <header className="flex h-[64px] flex-none items-center justify-between border-b border-[#e3f2f2] bg-white px-7">
        <span className="text-xl font-extrabold tracking-tight text-[#08383a]">ViOla</span>
        <span className="text-sm font-bold text-[#186a6a]">Sẵn sàng nhận cuộc gọi</span>
      </header>

      <div className="flex flex-1 flex-col items-center justify-center px-7 text-center">
        <p className="text-[12px] font-bold tracking-[0.16em] text-[#186a6a] uppercase">
          Trợ lý đang trực
        </p>
        <h1 className="mt-2.5 text-[2.25rem] leading-[1.12] font-extrabold tracking-tight text-[#08383a]">
          Bấm một nút.
          <br />
          <span className="text-[#186a6a]">Nói một câu là xong.</span>
        </h1>

        <button
          type="button"
          onClick={onStartCall}
          aria-label="Bắt đầu cuộc gọi đặt xe"
          className="mt-1 cursor-pointer rounded-full transition-transform hover:scale-[1.03] active:scale-95"
        >
          <VoiceOrb orbState="hearing" />
        </button>

        <p className="text-base font-extrabold text-[#08383a]">Bắt đầu cuộc gọi</p>
        <p className="mt-1.5 text-[13px] text-[#456669]">
          Không tiện nói? Trong cuộc gọi luôn có ô nhập tay.
        </p>
      </div>

      <section className="flex-none border-t border-[#d3e9e9] bg-white px-7 pt-3.5 pb-4">
        <div className="flex items-baseline justify-between pb-2">
          <h2 className="text-[11px] font-extrabold tracking-[0.14em] text-[#456669] uppercase">
            Chuyến gần đây
          </h2>
          <span className="text-[12px] text-[#456669]">Của số điện thoại đang đăng nhập</span>
        </div>

        {trips.length === 0 ? (
          <p className="border-t border-[#f1f8f8] py-6 text-center text-[13px] text-[#456669]">
            {loading
              ? 'Đang tải chuyến đi…'
              : 'Chưa có chuyến nào. Chuyến đầu tiên sẽ xuất hiện ở đây ngay sau khi đặt xong.'}
          </p>
        ) : (
          <ul>
            {trips.map((trip) => (
              <li
                key={trip.id}
                className="flex items-center gap-4 border-t border-[#f1f8f8] py-2.5 text-[13px]"
              >
                <span
                  className="w-[96px] flex-none font-mono text-[12px] text-[#456669]"
                  title={trip.ref}
                >
                  {trip.when}
                </span>

                <span
                  className="min-w-0 flex-1 truncate font-bold text-[#08383a]"
                  title={`${trip.pickupFull} → ${trip.destinationFull}`}
                >
                  {trip.pickup} <span className="px-0.5 text-[#186a6a]">→</span> {trip.destination}
                </span>

                {trip.active && (
                  <span className="flex-none rounded-full border border-[#a3e4c4] bg-[#e2f4ea] px-2 py-0.5 text-[11px] font-extrabold text-[#106b45]">
                    Đang chạy
                  </span>
                )}
                {trip.byOperator && (
                  <span className="flex-none rounded-full border border-[#a8ecec] bg-[#e4f8f8] px-2 py-0.5 text-[11px] font-extrabold text-[#186a6a]">
                    Tổng đài viên đặt
                  </span>
                )}

                <span className="flex-none text-[12px] text-[#456669]">{trip.vehicleLabel}</span>
                <span className="w-[92px] flex-none text-right font-mono font-extrabold text-[#106b45]">
                  {trip.fare}
                </span>

                <button
                  type="button"
                  onClick={() => onRepeat(trip.repeatUtterance)}
                  title={`Mở cuộc gọi và nói: “${trip.repeatUtterance}”`}
                  className="flex flex-none cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#b9dcdc] bg-[#f2fbfb] px-3 py-1.5 text-[12px] font-extrabold text-[#186a6a] transition-colors hover:bg-[#e4f8f8]"
                >
                  <RotateCcw size={12} /> Đi lại
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
