import React from 'react';
import { Headphones, Mic, ShieldCheck } from 'lucide-react';

import { VoiceOrb } from './VoiceOrb';

interface LandingScreenProps {
  onStart: () => void;
  onStaffLogin: () => void;
}

/**
 * The way in.
 *
 * The prototype opened straight onto a live call with a role switcher — which
 * is what a demo needs and not what a product looks like. This screen, and the
 * sign-in behind it, are lifted from the retired v1 client and repainted for
 * the light ground: the same copy, the same two doors.
 */
export const LandingScreen: React.FC<LandingScreenProps> = ({ onStart, onStaffLogin }) => {
  return (
    <div className="flex w-full max-w-[1100px] flex-col items-center justify-center gap-8 py-8 lg:flex-row lg:gap-14">
      <div className="max-w-xl">
        <p className="text-[0.75rem] font-bold tracking-[0.18em] text-[#186a6a] uppercase">
          Đặt xe bằng giọng nói
        </p>
        <h1 className="mt-3 text-[2.4rem] leading-[1.1] font-extrabold tracking-tight text-[#08383a] sm:text-[3rem]">
          Nói một câu.
          <br />
          <span className="text-[#186a6a]">AloSM lo phần còn lại.</span>
        </h1>
        <p className="mt-4 text-[1rem] leading-relaxed text-[#3d6265]">
          Toàn bộ hành trình đặt xe — điểm đón, điểm đến, hạng xe, giờ hẹn, xác nhận cước — hoàn
          tất được chỉ bằng lời nói. Màn hình ở đây để phản chiếu cuộc hội thoại, không phải để
          anh/chị phải thao tác thêm.
        </p>

        <ul className="mt-6 space-y-2.5 text-[0.9rem] text-[#3d6265]">
          <li className="flex items-start gap-2.5">
            <ShieldCheck size={17} className="mt-0.5 flex-none text-[#1f7e7e]" />
            AloSM luôn đọc lại địa chỉ và chờ anh/chị xác nhận trước khi đặt xe.
          </li>
          <li className="flex items-start gap-2.5">
            <Headphones size={17} className="mt-0.5 flex-none text-[#1f7e7e]" />
            Nghe không rõ hoặc yêu cầu phức tạp, cuộc gọi được chuyển sang tổng đài viên thật.
          </li>
        </ul>

        <div className="mt-8 flex flex-wrap gap-3">
          <button
            type="button"
            onClick={onStart}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[#1f7e7e] px-5 py-3 text-[0.95rem] font-extrabold text-white transition-colors hover:bg-[#186a6a]"
          >
            <Mic size={17} /> Bắt đầu đặt xe
          </button>
          <button
            type="button"
            onClick={onStaffLogin}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[#b9dcdc] bg-white/70 px-5 py-3 text-[0.95rem] font-extrabold text-[#186a6a] transition-colors hover:bg-white"
          >
            <Headphones size={17} /> Đăng nhập nội bộ
          </button>
        </div>
      </div>

      <div className="flex-none">
        <VoiceOrb orbState="hearing" />
      </div>
    </div>
  );
};
