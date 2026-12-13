import React from 'react';
import { Car, Users, Zap, Check, Sparkles, Clock } from 'lucide-react';
import { CarOption } from '../types';

interface CarSelectorProps {
  /** Vehicle classes the gateway offers, already priced. */
  cars: CarOption[];
  selectedIndex: number;
  onSelectCar: (index: number) => void;
  isAppView?: boolean;
}

export const CarSelector: React.FC<CarSelectorProps> = ({
  cars,
  selectedIndex,
  onSelectCar,
  isAppView = false,
}) => {
  return (
    <div className={`grid ${isAppView ? 'grid-cols-1 gap-2.5' : 'grid-cols-3 gap-3.5'}`}>
      {cars.map((car, i) => {
        const isPicked = selectedIndex === i;
        const tag = i === 0 ? 'Phổ biến nhất' : i === 1 ? 'Rộng rãi 7 chỗ' : 'Tiết kiệm 20%';

        if (isAppView) {
          return (
            <div
              key={car.id}
              onClick={() => onSelectCar(i)}
              className={`border-2 rounded-2xl p-3 flex items-center gap-3 cursor-pointer transition-all duration-200 active:scale-[0.98] ${
                isPicked
                  ? 'border-[#1f7e7e] bg-[#e4f8f8] shadow-sm ring-2 ring-[#1f7e7e]/20'
                  : 'border-[#b9dcdc] bg-white hover:border-[#2e9e9e] hover:bg-[#f2fbfb]'
              }`}
            >
              <div
                className={`w-11 h-11 rounded-xl grid place-items-center flex-none transition-colors shadow-2xs ${
                  isPicked ? 'bg-[#1f7e7e] text-white' : 'bg-[#f2fbfb] text-[#456669]'
                }`}
              >
                {i === 1 ? <Users size={20} /> : i === 2 ? <Zap size={20} /> : <Car size={20} />}
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="font-bold text-[0.92rem] text-[#08383a] truncate">{car.name}</span>
                  {isPicked && (
                    <span className="text-[12px] font-bold text-[#106b45] bg-[#e2f4ea] px-1.5 py-0.5 rounded-full flex items-center gap-0.5 flex-none">
                      <Check size={10} strokeWidth={3} />
                    </span>
                  )}
                </div>
                <div className="text-[0.75rem] text-[#456669] mt-0.5">{car.category} · {car.seats}</div>
                <div className="text-[0.75rem] text-[#186a6a] font-semibold mt-0.5">
                  Nói: “{car.sayPrompt}”
                </div>
              </div>

              <div className="text-right flex-none">
                <div className="font-mono text-[1.05rem] font-bold text-[#106b45]">
                  {car.priceFormatted}
                </div>
                <div className="text-[0.75rem] text-[#456669] flex items-center justify-end gap-1 mt-0.5">
                  <Clock size={11} /> ~{car.etaPickupMinutes}′ đón
                </div>
              </div>
            </div>
          );
        }

        return (
          <div
            key={car.id}
            onClick={() => onSelectCar(i)}
            className={`border-2 rounded-2xl p-4 flex flex-col justify-between cursor-pointer transition-all duration-200 relative overflow-hidden group hover:shadow-md ${
              isPicked
                ? 'border-[#1f7e7e] bg-[#e4f8f8] shadow-md ring-2 ring-[#1f7e7e]/25'
                : 'border-[#b9dcdc] bg-white hover:border-[#2e9e9e] hover:bg-[#f2fbfb]'
            }`}
          >
            {/* Top Badge */}
            <div className="flex items-center justify-between mb-3">
              <span
                className={`text-[12px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full ${
                  isPicked
                    ? 'bg-[#1f7e7e] text-white'
                    : 'bg-[#f2fbfb] text-[#456669] border border-[#d3e9e9]'
                }`}
              >
                {tag}
              </span>

              {isPicked && (
                <span className="text-[0.75rem] font-bold text-[#106b45] bg-[#e2f4ea] px-2 py-0.5 rounded-full flex items-center gap-1 border border-[#a3e4c4]">
                  <Check size={12} strokeWidth={3} /> Đã chọn
                </span>
              )}
            </div>

            <div>
              <div className="flex items-center gap-3">
                <div
                  className={`w-12 h-12 rounded-xl grid place-items-center transition-colors shadow-2xs flex-none ${
                    isPicked ? 'bg-[#1f7e7e] text-white' : 'bg-[#f2fbfb] text-[#456669]'
                  }`}
                >
                  {i === 1 ? <Users size={22} /> : i === 2 ? <Zap size={22} /> : <Car size={22} />}
                </div>

                <div>
                  <h3 className="text-[1.08rem] font-bold text-[#08383a] leading-tight">
                    {car.name}
                  </h3>
                  <p className="text-[0.8rem] text-[#456669] mt-0.5">
                    {car.category} · {car.seats}
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-4 pt-3.5 border-t border-[#d3e9e9]">
              <div className="flex items-baseline justify-between">
                <span className="font-mono text-[1.32rem] font-extrabold text-[#106b45]">
                  {car.priceFormatted}
                </span>
                <span className="text-[0.78rem] text-[#456669] flex items-center gap-1">
                  <Clock size={12} className="text-[#186a6a]" /> Đón ~{car.etaPickupMinutes}′
                </span>
              </div>

              <div className="mt-2.5 text-[0.82rem] text-[#186a6a] font-semibold bg-white/80 border border-[#b9dcdc] rounded-lg py-1 px-2.5 text-center group-hover:bg-[#d5f5f5] transition-colors">
                Nói bằng giọng nói: <b className="text-[#08383a]">“{car.sayPrompt}”</b>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};
