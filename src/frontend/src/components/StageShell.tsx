import React from 'react';
import { LogOut, Mic } from 'lucide-react';
import { isOfflineMode } from '@/lib/config';

interface StageShellProps {
  children: React.ReactNode;
  /**
   * Which console is open, as a badge — not a switcher. The role belongs to
   * the session the gateway issued; nothing in the chrome can change it.
   */
  role?: React.ReactNode;
  /** Masked phone or employee id of whoever is signed in. */
  identity?: string;
  onSignOut?: () => void;
}

/**
 * The ground every screen sits on.
 *
 * The prototype put the product on a dark stage; this build inverts it — the
 * ground is #dceeee and the chrome is light with it, so the white panels read
 * as raised rather than lit. The chrome budget stays what Revision 11 cut it
 * to: one 44px band.
 */
export const StageShell: React.FC<StageShellProps> = ({ children, role, identity, onSignOut }) => {
  return (
    <div className="min-h-screen w-full bg-[#dceeee] text-[#08383a] flex flex-col items-center justify-start overflow-x-hidden font-sans selection:bg-[#40c0c0] selection:text-[#08383a]">
      {/* Atmosphere — a whisper only: the ground is #dceeee and should read as it */}
      <div className="fixed inset-0 pointer-events-none z-0">
        <div className="absolute -top-[25%] -left-[10%] w-[60vw] h-[60vw] rounded-full bg-[#7fe0e0]/16 blur-[140px]" />
        <div className="absolute top-[45%] -right-[15%] w-[50vw] h-[50vw] rounded-full bg-[#40c0c0]/8 blur-[160px]" />
      </div>

      <header className="relative z-30 w-full flex-none h-11 flex items-center gap-4 px-4 bg-white/85 backdrop-blur-md border-b border-[#c6e4e4]">
        <div className="flex items-center gap-2 flex-none">
          <div className="w-6 h-6 rounded-[7px] bg-[#40c0c0] grid place-items-center text-[#06282a]">
            <Mic size={14} />
          </div>
          <span className="text-sm font-extrabold tracking-tight text-[#08383a]">ViOla</span>
          <span className="text-[12px] font-medium text-[#456669] hidden sm:inline">
            Đặt xe bằng giọng nói
          </span>
        </div>

        {role}

        <div className="ml-auto flex flex-none items-center gap-2.5">
          {isOfflineMode && (
            <span
              className="rounded-full border border-[#e6c78f] bg-[#fdf1df] px-2 py-0.5 text-[12px] font-bold text-[#9c5a00]"
              title="Bản trình diễn: không có gateway, mọi số liệu là hằng số trong mã nguồn"
            >
              Mô phỏng
            </span>
          )}

          {identity && (
            <span className="hidden text-[0.75rem] font-semibold text-[#186a6a] sm:inline">
              {identity}
            </span>
          )}

          {onSignOut && (
            <button
              type="button"
              onClick={onSignOut}
              className="flex cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-[0.75rem] font-bold text-[#186a6a] transition-colors hover:bg-[#e4f8f8] hover:text-[#08383a]"
            >
              <LogOut size={13} /> Thoát
            </button>
          )}
        </div>
      </header>

      {children}
    </div>
  );
};
