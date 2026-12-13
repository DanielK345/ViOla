import React from 'react';

interface VoiceOrbProps {
  orbState: 'talking' | 'hearing' | 'idle';
  isMini?: boolean;
}

export const VoiceOrb: React.FC<VoiceOrbProps> = ({ orbState, isMini = false }) => {
  if (isMini) {
    const bars = [10, 18, 28, 38, 44, 34, 24, 16, 10];
    return (
      <div className="relative flex-none w-[52px] h-[52px] rounded-full bg-[radial-gradient(circle_at_35%_30%,#b7f0f0_0%,#40c0c0_55%,#1f7e7e_100%)] grid place-items-center shadow-[0_4px_16px_rgba(8,56,58,0.22)] overflow-hidden">
        <div className="flex items-center gap-[3px] h-[26px]">
          {bars.map((h, i) => (
            <i
              key={i}
              className={`w-[3px] rounded-full bg-white transition-all ${
                orbState === 'talking'
                  ? 'animate-[vu_1.1s_ease-in-out_infinite]'
                  : orbState === 'hearing'
                  ? 'animate-[vu_1.7s_ease-in-out_infinite]'
                  : 'h-[6px]'
              }`}
              style={{
                height: orbState === 'idle' ? '6px' : `${h}px`,
                animationDelay: `${(i * 0.08).toFixed(2)}s`,
                opacity: i === 4 ? 1 : 0.85,
              }}
            />
          ))}
        </div>
      </div>
    );
  }

  const bars = [24, 40, 60, 80, 96, 78, 56, 36, 22];

  return (
    <div className="relative w-[260px] h-[260px] mx-auto grid place-items-center flex-none my-2">
      {/* Outer concentric pulse rings */}
      <span className="absolute inset-0 rounded-full border border-[#40c0c0]/40 animate-pulse-ring pointer-events-none" />
      <span className="absolute inset-6 rounded-full border border-[#40c0c0]/25 pointer-events-none" />
      <span className="absolute inset-12 rounded-full border border-[#40c0c0]/15 pointer-events-none" />

      {/* Main Turquoise Gradient Orb */}
      <div className="relative z-10 w-36 h-36 rounded-full bg-[radial-gradient(circle_at_32%_28%,#ffffff_0%,#b7f0f0_22%,#40c0c0_58%,#1f7e7e_100%)] flex items-center justify-center shadow-[0_12px_42px_rgba(31,126,126,0.38),inset_0_2px_6px_rgba(255,255,255,0.85)]">
        {/* Soft breathing pulse */}
        <span className="absolute inset-0 rounded-full bg-white/20 animate-br pointer-events-none" />

        {/* Audio equalizer wave bars */}
        <div className="relative z-20 flex items-center gap-[5px] h-[64px]">
          {bars.map((h, i) => (
            <i
              key={i}
              className={`w-[5px] rounded-full bg-white shadow-[0_1px_3px_rgba(8,56,58,0.3)] transition-all duration-200 ${
                orbState === 'talking'
                  ? 'animate-[vu_1.1s_ease-in-out_infinite]'
                  : orbState === 'hearing'
                  ? 'animate-[vu_1.7s_ease-in-out_infinite]'
                  : 'h-[10px]'
              }`}
              style={{
                height: orbState === 'idle' ? '10px' : `${h}px`,
                animationDelay: `${(i * 0.07).toFixed(2)}s`,
                opacity: i === 4 ? 1 : i === 3 || i === 5 ? 0.9 : 0.75,
              }}
            />
          ))}
        </div>
      </div>
    </div>
  );
};
