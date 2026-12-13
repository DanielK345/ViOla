import { Users } from 'lucide-react';

/**
 * Khách đã xin gặp tổng đài viên và đang chờ tới lượt.
 *
 * Con số đến từ `handoff.position` trên chính socket cuộc gọi — máy chủ đếm
 * những hàng vào trước mà vẫn đang chờ. Trình duyệt không suy ra gì thêm: nó
 * không biết hàng đợi, và một con số đoán ở đây là một lời hứa với người đang
 * ngồi đợi thật.
 *
 * Câu chữ cố tình nói đúng thứ đếm được. «Còn 2 người chờ trước bạn» là sự
 * thật kiểm chứng được; «bạn là người thứ 3» thì không — tổng đài viên được
 * chọn bất kỳ hàng nào trên bảng, nên thứ tự vào hàng không phải thứ tự phục
 * vụ. Ở mức 0 cũng vậy: «không còn ai chờ trước bạn», chứ không phải «bạn là
 * người tiếp theo».
 */
export function QueueWaitNotice({ ahead }: { ahead: number }) {
  return (
    <div
      className="flex items-center gap-2.5 rounded-xl border border-[#f0d99a] bg-[#fdf7e7] px-3 py-2"
      aria-live="polite"
    >
      <span className="relative flex h-7 w-7 flex-none items-center justify-center rounded-full bg-[#f6ecc9]">
        <Users size={14} className="text-[#8d6e03]" />
        <span className="absolute -top-0.5 -right-0.5 h-2 w-2 animate-pulse rounded-full bg-[#e2a03f]" />
      </span>
      <div className="min-w-0">
        <p className="text-[12px] font-extrabold text-[#7a5f02]">Đang chờ tổng đài viên</p>
        <p className="text-[12px] font-semibold text-[#8d6e03]">
          {ahead === 0 ? (
            'Không còn ai chờ trước bạn.'
          ) : (
            <>
              Còn <span className="font-extrabold tabular-nums">{ahead}</span> người chờ trước
              bạn.
            </>
          )}
        </p>
      </div>
    </div>
  );
}
