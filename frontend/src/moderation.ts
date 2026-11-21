export type DecisionAction = 'APPROVE' | 'HIDE' | 'REQUEST_MORE_REVIEW' | 'OVERTURNED' | 'UPHELD';

type Clause = { id: string; title: string; text: string; labels?: string[] };

const personalAttackExplanation =
  'Cách diễn đạt mang tính công kích, xúc phạm hoặc hạ thấp người khác thay vì trao đổi về ý kiến.';

const explanations: Record<string, string> = {
  toxic: personalAttackExplanation,
  insult: personalAttackExplanation,
  threat:
    'Lời lẽ đe dọa gây tổn hại hoặc cổ vũ bạo lực đối với một người hay một nhóm người không được phép trong cộng đồng.',
  severe_toxic:
    'Nội dung có tính công kích nghiêm trọng hoặc cổ vũ gây tổn hại, vượt quá phạm vi tranh luận được phép.',
  identity_hate:
    'Việc công kích hoặc hạ thấp con người dựa trên danh tính hay đặc điểm nhóm vi phạm quy tắc tôn trọng cộng đồng; việc chỉ nhắc đến một nhóm không phải là căn cứ xử lý.',
  obscene:
    'Ngôn từ tục tĩu hoặc có tính tình dục được dùng để quấy rối người khác không được phép; cần phân biệt với trích dẫn và mục đích giáo dục.',
};

export function decisionPresets(
  clauses: Clause[],
  text: string,
  appeal: boolean,
  version?: number,
) {
  const excerpt = text.length > 240 ? text.slice(0, 240) + '…' : text;
  const content = excerpt ? `Nội dung được xem xét: “${excerpt}”` : '';
  const policy = version == null ? 'quy tắc cộng đồng' : `quy tắc cộng đồng phiên bản ${version}`;
  return [
    {
      id: 'no_violation',
      label: 'Không vi phạm quy tắc cộng đồng',
      action: (appeal ? 'OVERTURNED' : 'APPROVE') as DecisionAction,
      actionLabel: appeal ? 'Chấp nhận khiếu nại' : 'Duyệt đăng',
      reason: [
        `Sau khi xem xét nội dung và ngữ cảnh hiện có theo ${policy}, bộ phận kiểm duyệt chưa xác định được căn cứ để kết luận nội dung vi phạm. Việc được chuyển vào hàng đợi kiểm duyệt không đồng nghĩa với một kết luận vi phạm.`,
        content,
        appeal
          ? 'Khiếu nại của bạn được chấp nhận. Quyết định ẩn trước đó được hủy bỏ và nội dung được khôi phục hiển thị trong cộng đồng.'
          : 'Nội dung của bạn được duyệt đăng và có thể hiển thị trong cộng đồng. Bạn có thể tiếp tục trao đổi trên tinh thần tôn trọng người khác.',
      ]
        .filter(Boolean)
        .join('\n\n'),
    },
    ...clauses.map((cl) => ({
      id: `violation:${cl.id}`,
      label: `${cl.id} · ${cl.title}`,
      action: (appeal ? 'UPHELD' : 'HIDE') as DecisionAction,
      actionLabel: appeal ? 'Giữ quyết định ẩn' : 'Ẩn nội dung',
      reason: [
        `Nội dung được xác định vi phạm điều khoản ${cl.id} — ${cl.title}, thuộc ${policy}.`,
        `Quy định áp dụng: ${cl.text}`,
        ...new Set((cl.labels ?? []).map((label) => explanations[label]).filter(Boolean)),
        content,
        appeal
          ? 'Sau khi xem xét lại cùng thông tin khiếu nại, bộ phận kiểm duyệt giữ nguyên quyết định ẩn. Nội dung tiếp tục không được hiển thị công khai vì chưa đáp ứng điều khoản nêu trên.'
          : 'Nội dung được ẩn và không còn hiển thị công khai. Khi đăng nội dung khác, vui lòng loại bỏ cách diễn đạt vi phạm và tập trung vào vấn đề đang trao đổi. Nếu cho rằng quyết định chưa xét đúng ngữ cảnh, bạn có thể gửi khiếu nại từ trang cá nhân, kèm thông tin giải thích.',
      ]
        .filter(Boolean)
        .join('\n\n'),
    })),
    {
      id: 'more_context',
      label: 'Cần xem xét thêm ngữ cảnh',
      action: 'REQUEST_MORE_REVIEW' as DecisionAction,
      actionLabel: 'Yêu cầu xem xét thêm',
      reason: [
        `Thông tin hiện có chưa đủ để kết luận nội dung có vi phạm ${policy} hay không. Cần đối chiếu thêm chuỗi thảo luận, đối tượng được nhắc đến và mục đích sử dụng câu từ, chẳng hạn phân biệt lời nói trực tiếp với trích dẫn hoặc phản biện.`,
        content,
        'Ca được chuyển sang bước xem xét bổ sung. Trong thời gian này, nội dung chưa hiển thị công khai; đây chưa phải là kết luận vi phạm cuối cùng. Bạn sẽ nhận được thông báo khi có quyết định tiếp theo.',
      ]
        .filter(Boolean)
        .join('\n\n'),
    },
  ];
}
