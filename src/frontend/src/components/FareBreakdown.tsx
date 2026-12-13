import React from 'react';
import { ShieldCheck, Tag, Check, ArrowRight } from 'lucide-react';
import { CarOption } from '../types';
import { SimulatedValue } from '../ui/simulated';

interface FareBreakdownProps {
  cars: CarOption[];
  selectedCarIndex: number;
  isAppView?: boolean;
  distanceKm?: number;
  durationMinutes?: number;
}

export const FareBreakdown: React.FC<FareBreakdownProps> = ({
  cars,
  selectedCarIndex,
  isAppView = false,
  distanceKm = 0,
  durationMinutes = 0,
}) => {
  const currentCar = cars[selectedCarIndex] ?? cars[0] ?? null;
  if (!currentCar) {
    return (
      <div className="rounded-2xl border border-[#b9dcdc] bg-white p-4 text-sm font-semibold text-[#456669]">
        Chưa có báo giá — máy chủ sẽ gửi khi hai điểm đã xác nhận.
      </div>
    );
  }

  if (isAppView) {
    return (
      <div className="bg-white border border-[#b9dcdc] rounded-2xl p-3 shadow-2xs space-y-2.5">
        {/* Compact Price & Car row */}
        <div className="flex items-center justify-between">
          <div>
            <div className="flex items-baseline gap-1.5">
              <span className="font-mono font-extrabold text-[#106b45] leading-none text-2xl">
                {currentCar.priceFormatted}
              </span>
              <span className="text-[12px] font-semibold text-[#456669] line-through">
                <SimulatedValue need="giá gốc trước khuyến mãi và mức giảm — `FareQuote` chỉ phát `amount`, không có trường giảm giá">
                  {(parseInt(currentCar.priceFormatted.replace(/\D/g, '')) + 15000).toLocaleString('vi-VN')} đ
                </SimulatedValue>
              </span>
            </div>
            <div className="text-[12px] text-[#3d6265] flex items-center gap-1 font-semibold mt-0.5">
              <ShieldCheck size={13} className="text-[#106b45] flex-none" />
              Cước trọn gói · Không phụ phí
            </div>
          </div>

          <div className="flex flex-col items-end gap-1">
            <span className="bg-[#e4f8f8] text-[#186a6a] border border-[#a8ecec] px-2.5 py-0.5 rounded-full text-xs font-extrabold">
              {currentCar.name}
            </span>
            <span className="bg-[#e2f4ea] text-[#106b45] border border-[#a3e4c4] px-2 py-0.5 rounded-full text-[12px] font-bold flex items-center gap-1">
              <Tag size={10} /> <SimulatedValue need="giá gốc trước khuyến mãi và mức giảm — `FareQuote` chỉ phát `amount`, không có trường giảm giá">-15k AI</SimulatedValue>
            </span>
          </div>
        </div>

        {/* 4 quick metrics in a clean horizontal strip */}
        <div className="grid grid-cols-4 gap-1.5 py-1.5 px-2 bg-[#f2fbfb] rounded-xl border border-[#d3e9e9] text-center">
          <div>
            <span className="text-[12px] uppercase font-bold text-[#456669] block">Khoảng cách</span>
            <span className="font-bold text-[#08383a] text-xs">{distanceKm} km</span>
          </div>
          <div>
            <span className="text-[12px] uppercase font-bold text-[#456669] block">Di chuyển</span>
            <span className="font-bold text-[#08383a] text-xs">~{durationMinutes}p</span>
          </div>
          <div>
            <span className="text-[12px] uppercase font-bold text-[#456669] block">Xe đến</span>
            <span className="font-bold text-[#106b45] text-xs">
              <SimulatedValue need="thời gian xe tới điểm đón — `FareQuote.eta_minutes` là thời gian đi hết chuyến, hai đại lượng khác nhau">{currentCar.etaPickupMinutes > 0 ? `~${currentCar.etaPickupMinutes}p` : '—'}</SimulatedValue>
            </span>
          </div>
          <div>
            <span className="text-[12px] uppercase font-bold text-[#456669] block">Phí cầu đường</span>
            <span className="font-bold text-[#106b45] text-xs">
              <SimulatedValue need="phí cầu đường — không trường nào trong `FareQuote` mang nghĩa này">0 đ</SimulatedValue>
            </span>
          </div>
        </div>

      </div>
    );
  }

  return (
    <div className="bg-white border border-[#b9dcdc] rounded-2xl p-5 shadow-sm space-y-3.5">
      {/* Header Price Banner */}
      <div className="flex items-baseline justify-between flex-wrap gap-2">
        <div>
          <div className="flex items-baseline gap-2">
            <span className="font-mono font-extrabold text-[#106b45] leading-none text-[2.2rem]">
              {currentCar.priceFormatted}
            </span>
            <span className="text-xs font-semibold text-[#456669] line-through">
              <SimulatedValue need="giá gốc trước khuyến mãi và mức giảm — `FareQuote` chỉ phát `amount`, không có trường giảm giá">
                {(parseInt(currentCar.priceFormatted.replace(/\D/g, '')) + 15000).toLocaleString('vi-VN')} đ
              </SimulatedValue>
            </span>
          </div>
          <div className="mt-1.5 text-[0.82rem] text-[#3d6265] flex items-center gap-1.5 font-medium">
            <ShieldCheck size={15} className="text-[#106b45] flex-none" />
            Cước trọn gói cố định · Không phát sinh phụ phí kẹt xe
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="bg-[#e2f4ea] text-[#106b45] border border-[#a3e4c4] px-2.5 py-1 rounded-full text-[0.75rem] font-bold flex items-center gap-1">
            <Tag size={11} /> <SimulatedValue need="giá gốc trước khuyến mãi và mức giảm — `FareQuote` chỉ phát `amount`, không có trường giảm giá">-15.000đ AI AloSM</SimulatedValue>
          </span>
          <span className="bg-[#e4f8f8] text-[#186a6a] border border-[#a8ecec] px-3 py-1 rounded-full text-[0.8rem] font-bold">
            {currentCar.name}
          </span>
        </div>
      </div>

      {/* Trip Matrix Details */}
      <div className={`pt-3 border-t border-[#d3e9e9] grid ${isAppView ? 'grid-cols-2 gap-2 text-[0.8rem]' : 'grid-cols-4 gap-3 text-[0.85rem]'}`}>
        <div className="bg-[#f2fbfb] p-2.5 rounded-xl border border-[#d3e9e9]">
          <span className="text-[12px] uppercase tracking-wider font-bold text-[#456669] block">Quãng đường</span>
          <span className="font-bold text-[#08383a] text-sm mt-0.5 block">{distanceKm} km</span>
        </div>
        <div className="bg-[#f2fbfb] p-2.5 rounded-xl border border-[#d3e9e9]">
          <span className="text-[12px] uppercase tracking-wider font-bold text-[#456669] block">Thời gian di chuyển</span>
          <span className="font-bold text-[#08383a] text-sm mt-0.5 block">~{durationMinutes} phút</span>
        </div>
        <div className="bg-[#f2fbfb] p-2.5 rounded-xl border border-[#d3e9e9]">
          <span className="text-[12px] uppercase tracking-wider font-bold text-[#456669] block">Thời gian xe đến</span>
          <span className="font-bold text-[#106b45] text-sm mt-0.5 block">
            <SimulatedValue need="thời gian xe tới điểm đón — `FareQuote.eta_minutes` là thời gian đi hết chuyến, hai đại lượng khác nhau">{currentCar.etaPickupMinutes > 0 ? `~${currentCar.etaPickupMinutes} phút` : '—'}</SimulatedValue>
          </span>
        </div>
        <div className="bg-[#f2fbfb] p-2.5 rounded-xl border border-[#d3e9e9]">
          <span className="text-[12px] uppercase tracking-wider font-bold text-[#456669] block">Phí cầu đường</span>
          <span className="font-bold text-[#106b45] text-sm mt-0.5 block">
            <SimulatedValue need="phí cầu đường — không trường nào trong `FareQuote` mang nghĩa này">Đã bao gồm</SimulatedValue>
          </span>
        </div>
      </div>

    </div>
  );
};
