import React from 'react';
import { MapPin, CheckCircle2, Navigation2, Edit3, ArrowDown } from 'lucide-react';
import { LocationPoint } from '../types';

interface AddressCardProps {
  kind: 'Điểm đón' | 'Điểm đến';
  data: LocationPoint | null;
  isAppView?: boolean;
  onEditClick?: () => void;
}

export const AddressCard: React.FC<AddressCardProps> = ({
  kind,
  data,
  isAppView = false,
  onEditClick,
}) => {
  if (!data) {
    return (
      <div className="bg-white border-2 border-dashed border-[#b9dcdc] rounded-2xl p-4 flex items-center justify-between shadow-2xs">
        <div>
          <span className="block text-[0.75rem] font-bold tracking-[0.14em] uppercase text-[#456669]">
            {kind}
          </span>
          <span className="block mt-1 text-[0.95rem] font-normal text-[#456669]">
            AloSM sẽ hỏi anh/chị bằng giọng nói...
          </span>
        </div>
        <span className="inline-flex items-center text-[0.75rem] font-bold py-1 px-3 rounded-full bg-[#f2fbfb] border border-[#d3e9e9] text-[#456669]">
          Chưa xác nhận
        </span>
      </div>
    );
  }

  const isCurrentGps = data.status === 'gps' || data.isCurrentLocation;
  const isConfirmed = data.status === 'ok';
  const isPending = data.status === 'now';

  const cardBorderClass = isPending
    ? 'border-2 border-[#1f7e7e] bg-[#e4f8f8] shadow-sm ring-2 ring-[#1f7e7e]/20'
    : 'border-2 border-[#b9dcdc] bg-white shadow-2xs hover:border-[#2e9e9e]';

  const chip = isConfirmed ? (
    <span className="inline-flex items-center gap-1 text-[0.75rem] font-bold py-1 px-3 rounded-full bg-[#e2f4ea] border border-[#a3e4c4] text-[#106b45] whitespace-nowrap shadow-2xs">
      <CheckCircle2 size={12} /> Đã xác nhận
    </span>
  ) : isCurrentGps ? (
    <span className="inline-flex items-center gap-1 text-[0.75rem] font-bold py-1 px-3 rounded-full bg-[#e4f8f8] border border-[#a8ecec] text-[#186a6a] whitespace-nowrap shadow-2xs">
      <Navigation2 size={12} /> Định vị GPS
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 text-[0.75rem] font-bold py-1 px-3 rounded-full bg-[#40c0c0] border border-[#2e9e9e] text-[#08383a] whitespace-nowrap shadow-2xs animate-pulse">
      <MapPin size={12} /> Chờ xác nhận
    </span>
  );

  if (isAppView) {
    return (
      <div className={`rounded-2xl p-3.5 ${cardBorderClass} transition-all duration-200`}>
        <div className="flex items-center justify-between gap-1 mb-1.5">
          <span className="text-[0.75rem] font-bold tracking-[0.14em] uppercase text-[#456669]">
            {kind}
          </span>
          <div className="flex items-center gap-1.5">
            {chip}
            {onEditClick && (
              <button
                type="button"
                onClick={onEditClick}
                className="p-1 text-[#456669] hover:text-[#186a6a] rounded cursor-pointer"
                title="Sửa địa chỉ"
              >
                <Edit3 size={12} />
              </button>
            )}
          </div>
        </div>

        <div className="mt-0.5 font-extrabold text-[0.98rem] leading-[1.3] text-[#08383a]">
          {data.address}
        </div>
        <div className="mt-0.5 text-[0.76rem] text-[#3d6265] truncate font-medium">
          {data.wardDistrictCity}
        </div>
      </div>
    );
  }

  return (
    <div
      className={`rounded-2xl p-4.5 grid grid-cols-[1fr_auto] gap-3 items-start ${cardBorderClass} transition-all duration-200`}
    >
      <div>
        <span className="block text-[0.75rem] font-bold tracking-[0.14em] uppercase text-[#456669]">
          {kind}
        </span>
        <span className="block mt-1 text-[1.12rem] font-extrabold text-[#08383a] leading-snug">
          {data.address}
        </span>
        <span className="block mt-0.5 text-[0.85rem] text-[#3d6265] font-medium">
          {data.wardDistrictCity}
        </span>

      </div>

      <div className="flex flex-col items-end gap-2.5">
        {chip}
        {onEditClick && (
          <button
            type="button"
            onClick={onEditClick}
            className="text-[0.78rem] font-bold text-[#186a6a] hover:text-[#08383a] bg-[#f2fbfb] border border-[#d3e9e9] px-2.5 py-1 rounded-lg flex items-center gap-1 cursor-pointer transition-colors shadow-2xs"
          >
            <Edit3 size={13} /> Sửa
          </button>
        )}
      </div>
    </div>
  );
};
