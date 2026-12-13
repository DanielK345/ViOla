import { useEffect, useRef, useState } from 'react';

/**
 * Một đoạn văn bản chỉ chiếm tối đa ba dòng, kèm lối mở ra khi bị cắt.
 *
 * Cắt chứ không cắt bỏ. Bàn tổng đài có bản ghi hội thoại, phiếu cuốc xe và
 * bản đồ tranh nhau đúng một cột: một câu khách đọc cả địa chỉ dài sẽ đẩy mọi
 * thứ khác xuống dưới màn hình. Nhưng chính câu đó lại thường là câu chứa địa
 * chỉ — nên «Xem thêm» phải luôn có, và chỉ hiện khi thật sự có phần bị giấu.
 *
 * Đo bằng `scrollHeight` sau khi đã cắt, không đếm ký tự: một câu 80 ký tự có
 * xuống dòng ba lần hay không còn tuỳ độ rộng cột, cỡ chữ và cả cách trình
 * duyệt ngắt từ tiếng Việt.
 *
 * «Ẩn bớt» chứ không phải «Thu gọn»: phiếu cuốc xe ngay bên cạnh đã có một nút
 * «Thu gọn» để đóng cả phiếu. Hai nút cùng chữ, cách nhau một gang tay, làm
 * hai việc khác hẳn nhau là một cái bẫy — bấm nhầm là mất cả phiếu đang làm dở.
 */
export function ClampedText({ text, className = '' }: { text: string; className?: string }) {
  const ref = useRef<HTMLParagraphElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [clipped, setClipped] = useState(false);

  // Tin mới thì thu lại — nếu không, một tin ngắn sau tin dài sẽ thừa hưởng
  // trạng thái «đang mở» của tin trước.
  useEffect(() => {
    setExpanded(false);
  }, [text]);

  useEffect(() => {
    const node = ref.current;
    // Chỉ đo lúc đang cắt: mở ra rồi thì `scrollHeight === clientHeight`, đo
    // tiếp sẽ tự kết luận «không bị cắt» và nút «Thu gọn» biến mất giữa chừng.
    if (!node || expanded) return;
    setClipped(node.scrollHeight - node.clientHeight > 1);
  }, [text, expanded]);

  return (
    <>
      <p ref={ref} className={`${expanded ? '' : 'line-clamp-3'} ${className}`}>
        {text}
      </p>
      {clipped && (
        <button
          type="button"
          onClick={() => setExpanded(!expanded)}
          className="mt-0.5 cursor-pointer text-[11px] font-bold text-[#186a6a] underline underline-offset-2 hover:text-[#08383a]"
        >
          {expanded ? 'Ẩn bớt' : 'Xem thêm'}
        </button>
      )}
    </>
  );
}
