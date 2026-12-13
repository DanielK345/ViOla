import React, { useState } from 'react';
import { Phone, CheckCircle, Car, ShieldCheck, Share2, Star, X } from 'lucide-react';
import { DriverInfo } from '../types';

interface DriverArrivingCardProps {
  driver: DriverInfo;
  pickupAddress: string;
  carName: string;
  bookingCode: string;
  /** Raw id behind the reference — tooltip and copy only, never rendered. */
  bookingCodeFull?: string | null;
  isAppView?: boolean;
  onCancelRide: () => void;
}

/**
 * Màn đón xe.
 *
 * Mô-típ là BIỂN SỐ. Ở khoảnh khắc này người dùng đứng ngoài đường, mắt đảo
 * giữa điện thoại và mặt phố — việc duy nhất họ phải làm là đối chiếu một dãy
 * ký tự với chiếc xe đang tới. Nên biển số là phần tử lớn nhất trên thẻ, còn
 * tên tài xế / hạng xe / mã chuyến là thông tin phụ trợ quanh nó.
 *
 * Bản trước in biển số 3 lần, hạng xe 2 lần, ETA 3 lần, và không lần nào là
 * hero — 602px nội dung nhồi vào 149px khung. Bản này mỗi dữ kiện xuất hiện
 * đúng một lần.
 */
export const DriverArrivingCard: React.FC<DriverArrivingCardProps> = ({
  driver,
  pickupAddress,
  carName,
  bookingCode,
  bookingCodeFull = null,
  isAppView = false,
  onCancelRide,
}) => {
  const [showCallModal, setShowCallModal] = useState(false);
  const [copied, setCopied] = useState(false);

  const handleShare = () => {
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className={`flex flex-col ${isAppView ? 'gap-2' : 'gap-3'}`}>
      {/* ---- Dải nhận diện: biển số là hero, ETA đứng cạnh làm mốc thời gian ---- */}
      <div
        className={`rounded-2xl bg-[#08383a] text-white ${
          isAppView ? 'p-3' : 'p-4'
        } shadow-sm relative overflow-hidden`}
      >
        <div className="absolute -top-10 -right-8 w-32 h-32 rounded-full bg-[#40c0c0]/10 blur-2xl pointer-events-none" />

        <div className="relative flex items-center justify-between gap-3">
          <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#7fe0e0] whitespace-nowrap">
            Đối chiếu biển số
          </span>
          <span className="inline-flex items-center gap-1 text-[12px] font-bold text-[#08383a] bg-[#40c0c0] px-2 py-0.5 rounded-full flex-none">
            <CheckCircle size={11} /> Đã nhận chuyến
          </span>
        </div>

        {/* Biển số: phần tử lớn nhất trên toàn màn — đọc được khi chỉ kịp nhìn một giây */}
        <div className="relative mt-1.5 flex items-end justify-between gap-3">
          <span
            className={`font-mono font-extrabold leading-none text-white whitespace-nowrap ${
              isAppView ? 'text-[26px]' : 'text-[40px]'
            }`}
          >
            {driver.licensePlate}
          </span>
          <span className="flex items-baseline gap-1 flex-none pb-0.5">
            <span
              className={`font-mono font-extrabold leading-none text-[#40c0c0] ${
                isAppView ? 'text-[26px]' : 'text-[32px]'
              }`}
            >
              {driver.etaMinutes}
            </span>
            <span className="text-[12px] font-bold text-[#7fe0e0]">phút nữa</span>
          </span>
        </div>

        <div className="relative mt-2 pt-2 border-t border-white/15 flex items-center gap-2 text-[12px] font-semibold text-[#c9f0f0]">
          <Car size={13} className="text-[#40c0c0] flex-none" />
          {/* driver.carModel đã chứa màu sơn trong ngoặc — không in màu thành trường riêng */}
          <span className="leading-snug">{driver.carModel}</span>
          <span className="ml-auto flex-none font-mono text-[#7fe0e0]">còn {driver.distanceKm} km</span>
        </div>
      </div>

      {/* ---- Tài xế + hành động: một dải, nút gọi là hành động chính ---- */}
      <div
        className={`bg-white border border-[#b9dcdc] rounded-2xl ${
          isAppView ? 'p-2.5' : 'p-4'
        } flex items-center gap-3 shadow-xs`}
      >
        <div className="relative flex-none">
          <img
            src={driver.avatarUrl}
            alt={driver.name}
            referrerPolicy="no-referrer"
            className={`rounded-full object-cover border-2 border-[#106b45] ${
              isAppView ? 'w-11 h-11' : 'w-12 h-12'
            }`}
          />
          <span className="absolute -bottom-1 -right-1 bg-[#f5b71d] text-[#08383a] text-[12px] font-extrabold px-1 rounded-full border border-white flex items-center gap-0.5">
            <Star size={9} fill="currentColor" /> {driver.rating}
          </span>
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <span className="font-extrabold text-[15px] text-[#08383a] leading-snug whitespace-nowrap">{driver.name}</span>
            <ShieldCheck size={14} className="text-[#106b45] flex-none" aria-label="Tài xế đã xác thực" />
          </div>
          <div className="text-[12px] text-[#456669] font-medium leading-snug whitespace-nowrap">
            {driver.tripCount.toLocaleString('vi-VN')} chuyến an toàn
          </div>
        </div>

        <button
          type="button"
          onClick={() => setShowCallModal(true)}
          className="flex-none flex items-center gap-1.5 bg-[#106b45] hover:bg-[#0c5336] text-white text-[13px] font-extrabold py-2 px-3.5 rounded-xl shadow-xs transition-colors cursor-pointer active:scale-95"
        >
          <Phone size={14} /> Gọi
        </button>
      </div>

      {copied && (
        <div className="text-center text-[12px] font-bold text-[#106b45] bg-[#e2f4ea] py-1.5 rounded-xl border border-[#a3e4c4]">
          ✓ Đã sao chép link chia sẻ hành trình
        </div>
      )}

      {/* ---- Dòng chân: điểm đón + mã chuyến + huỷ. Mỗi thứ xuất hiện đúng một lần ---- */}
      <div className={`flex text-[12px] ${isAppView ? 'flex-col gap-1.5' : 'items-start gap-2'}`}>
        <div className="min-w-0 flex-1">
          <span className="text-[#456669] font-semibold">Đón tại </span>
          <span className="text-[#08383a] font-bold leading-snug">{pickupAddress}</span>
          <span className="mt-0.5 flex items-baseline gap-1.5 font-mono text-[#456669]">
            <span className="flex-none">{carName} ·</span>
            <button
              type="button"
              onClick={() => {
                if (bookingCodeFull) void navigator.clipboard?.writeText(bookingCodeFull)
                handleShare()
              }}
              title={bookingCodeFull ?? bookingCode}
              className="min-w-0 truncate text-left font-mono text-[#186a6a] underline decoration-dotted underline-offset-2 hover:text-[#08383a]"
            >
              {bookingCode}
            </button>
          </span>
        </div>
        <div className={`flex items-center gap-1.5 ${isAppView ? 'self-end' : 'flex-none'}`}>
          <button
            type="button"
            onClick={handleShare}
            className="flex items-center gap-1 text-[12px] font-bold text-[#456669] bg-[#f2fbfb] border border-[#d3e9e9] px-2.5 py-1.5 rounded-lg hover:bg-[#e4f8f8] transition-colors cursor-pointer whitespace-nowrap"
          >
            <Share2 size={12} /> Chia sẻ
          </button>
          <button
            type="button"
            onClick={onCancelRide}
            className="flex items-center gap-1 text-[12px] font-bold text-[#a82a22] bg-[#fef2f2] border border-[#fecaca] px-2.5 py-1.5 rounded-lg hover:bg-[#fee2e2] transition-colors cursor-pointer whitespace-nowrap"
          >
            <X size={12} /> Huỷ
          </button>
        </div>
      </div>

      {showCallModal && (
        <div className="absolute inset-0 z-50 bg-black/50 backdrop-blur-xs grid place-items-center p-4">
          <div className="bg-white rounded-3xl p-5 w-full max-w-xs text-center shadow-2xl border border-[#b9dcdc]">
            <div className="w-14 h-14 rounded-full bg-[#e2f4ea] text-[#106b45] mx-auto grid place-items-center mb-2.5">
              <Phone size={26} className="animate-bounce" />
            </div>
            <h4 className="font-extrabold text-[#08383a] text-[17px]">Đang gọi {driver.name}</h4>
            <p className="text-[13px] text-[#186a6a] mt-1 font-mono font-bold">{driver.phone}</p>
            <p className="text-[12px] text-[#456669] mt-2 leading-relaxed">
              AloSM mã hoá số điện thoại của cả hai bên qua tổng đài ảo.
            </p>
            <button
              type="button"
              onClick={() => setShowCallModal(false)}
              className="mt-4 w-full py-2.5 rounded-2xl bg-[#c0332a] text-white font-bold text-[13px] cursor-pointer hover:bg-[#a52820] active:scale-95 transition-all"
            >
              Kết thúc cuộc gọi
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
