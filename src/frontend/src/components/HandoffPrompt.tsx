import { PhoneForwarded, RotateCcw, Undo2 } from 'lucide-react';

/**
 * Hai lúc AloSM hỏi khách về tổng đài viên, và cái nút tương ứng của mỗi lúc.
 *
 * - `offer`: AloSM *gợi ý* chuyển tổng đài vì cùng một yêu cầu đã trượt nhiều
 *   lần. Chưa có gì vào hàng chờ; «Chuyển» mới là câu «có», «Thử lại» là câu
 *   «không» và AloSM hỏi lại đúng câu đang dở. Nói «có» / «thử lại» thành lời
 *   cũng được — nút chỉ là đường tắt cho người đang nhìn màn hình.
 * - `waiting`: đã vào hàng chờ mà chưa ai nhận. «Quay lại trợ lý» rút yêu cầu
 *   và đơn đang dở được tiếp tục. Khi tổng đài viên đã nhận thì máy chủ từ
 *   chối, nên màn hình thôi hiện nút này từ lúc đó (`waiting` chuyển sang
 *   false) thay vì để khách bấm vào một nút sẽ không làm gì.
 *
 * Cùng một dải màu với `QueueWaitNotice` để hai thứ này đọc như một cụm.
 */
export function HandoffPrompt({
  offer,
  waiting,
  busy = false,
  onAccept,
  onDecline,
  onReturn,
}: {
  offer: boolean;
  waiting: boolean;
  busy?: boolean;
  onAccept: () => void;
  onDecline: () => void;
  onReturn: () => void;
}) {
  if (!offer && !waiting) return null;

  const button =
    'inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12px] font-extrabold transition-colors disabled:cursor-not-allowed disabled:opacity-60';

  return (
    <div
      role="group"
      aria-label={offer ? 'Gợi ý chuyển tổng đài viên' : 'Đang chờ tổng đài viên'}
      aria-live="polite"
      className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-[#f0d99a] bg-[#fdf7e7] px-3.5 py-2.5"
    >
      <div className="min-w-0">
        <p className="text-[13px] font-extrabold text-[#7a5f02]">
          {offer ? 'Anh/chị muốn gặp tổng đài viên không?' : 'Đang chờ tổng đài viên'}
        </p>
        <p className="text-[12px] font-semibold text-[#8d6e03]">
          {offer
            ? 'AloSM chưa hiểu được yêu cầu này. Chuyển tổng đài hoặc thử nói lại, tùy anh/chị.'
            : 'Nếu anh/chị tự đặt được, có thể quay lại với trợ lý bất cứ lúc nào trước khi tổng đài viên nhận.'}
        </p>
      </div>
      <div className="flex flex-none items-center gap-2">
        {offer ? (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={onDecline}
              className={`${button} border border-[#e2c978] bg-white text-[#7a5f02] hover:bg-[#fbf1d2]`}
            >
              <RotateCcw size={13} aria-hidden="true" />
              Thử lại
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={onAccept}
              className={`${button} bg-[#8d6e03] text-white hover:bg-[#755b02]`}
            >
              <PhoneForwarded size={13} aria-hidden="true" />
              Chuyển tổng đài
            </button>
          </>
        ) : (
          <button
            type="button"
            disabled={busy}
            onClick={onReturn}
            className={`${button} border border-[#e2c978] bg-white text-[#7a5f02] hover:bg-[#fbf1d2]`}
          >
            <Undo2 size={13} aria-hidden="true" />
            Quay lại trợ lý
          </button>
        )}
      </div>
    </div>
  );
}
