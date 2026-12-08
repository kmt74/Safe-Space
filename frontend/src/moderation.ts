export type DecisionAction = 'APPROVE' | 'HIDE' | 'REQUEST_MORE_REVIEW' | 'OVERTURNED' | 'UPHELD';

export type Clause = { id: string; title: string; text: string; labels?: string[] };

export type AccountAction = 'WARN' | 'BAN' | 'DISMISS' | 'LIFT';

function clauseBasis(clause: Clause, version?: number) {
  const policy = version == null ? 'quy tắc cộng đồng' : `quy tắc cộng đồng phiên bản ${version}`;
  return [
    `Nội dung được xác định vi phạm điều khoản ${clause.id} — ${clause.title}, thuộc ${policy}.`,
    `Quy định áp dụng: ${clause.text}`,
  ];
}

export function accountDecisionPresets(
  action: AccountAction,
  clauses: Clause[],
  version: number | undefined,
  hours: number,
  alreadyBanned: boolean,
) {
  const effect =
    action === 'BAN'
      ? `Tài khoản của bạn bị cấm đăng bài và phản hồi mới trong ${hours} giờ kể từ thời điểm quyết định. Bạn vẫn có thể đăng nhập, đọc nội dung và gửi yêu cầu xem xét lại. Hết thời hạn, quyền đăng được tự động khôi phục.`
      : `Đây là cảnh cáo về hành vi đã được xem xét, không áp dụng thêm lệnh cấm đăng.${alreadyBanned ? ' Lệnh cấm đang có vẫn giữ nguyên thời hạn.' : ' Bạn vẫn được đăng bài và phản hồi.'}`;
  const separate =
    'Quyết định này không tự ẩn hoặc khôi phục bài viết, phản hồi; từng nội dung được xét duyệt riêng.';
  const appeal =
    'Nếu cho rằng quyết định chưa xét đúng ngữ cảnh, bạn có thể yêu cầu xem xét lại tại mục Hoạt động.';
  const option = (id: string, label: string, basis: string[], consequence: string) => ({
    id,
    label,
    action,
    reason: [
      ...basis,
      consequence,
      separate,
      ...(['WARN', 'BAN'].includes(action) ? [appeal] : []),
    ].join('\n\n'),
  });
  if (action === 'DISMISS')
    return [
      option(
        'insufficient_evidence',
        'Chưa đủ căn cứ xác nhận spam',
        [
          'Sau khi xem bằng chứng và ngữ cảnh, bộ phận kiểm duyệt chưa đủ căn cứ kết luận tài khoản có hành vi spam. Tín hiệu tự động không phải là kết luận vi phạm.',
        ],
        'Cảnh báo được đóng và không áp dụng cảnh cáo hoặc lệnh cấm mới. Các quyết định xử lý trước đó, nếu có, vẫn giữ nguyên.',
      ),
      option(
        'legitimate_activity',
        'Hoạt động hợp lệ theo ngữ cảnh',
        [
          'Sau khi đối chiếu chuỗi thảo luận, hoạt động được cảnh báo có mục đích trao đổi hợp lệ và chưa đủ căn cứ xác định là spam.',
        ],
        'Cảnh báo được đóng và không áp dụng cảnh cáo hoặc lệnh cấm mới. Các quyết định xử lý trước đó, nếu có, vẫn giữ nguyên.',
      ),
    ];
  if (action === 'LIFT')
    return [
      option(
        'context_corrected',
        'Ngữ cảnh bổ sung không còn đủ căn cứ duy trì cấm',
        [
          'Sau khi xem lại bằng chứng và ngữ cảnh bổ sung, bộ phận kiểm duyệt không còn đủ căn cứ để tiếp tục hạn chế quyền đăng của tài khoản.',
        ],
        'Lệnh cấm hiện hành được kết thúc sớm. Bạn được đăng bài và phản hồi trở lại. Việc gỡ cấm không xóa lịch sử quyết định; yêu cầu xem xét lại quyết định trước đó vẫn được xem xét riêng.',
      ),
      option(
        'restriction_no_longer_needed',
        'Không cần tiếp tục hạn chế quyền đăng',
        [
          'Sau khi rà soát bằng chứng, lịch sử xử lý và mức độ cần thiết của biện pháp hạn chế, bộ phận kiểm duyệt quyết định kết thúc lệnh cấm sớm.',
        ],
        'Bạn được đăng bài và phản hồi trở lại. Việc gỡ cấm không hủy kết luận vi phạm trước đó và không xóa lịch sử quyết định.',
      ),
    ];
  return [
    ...clauses.map((clause) =>
      option(
        `violation:${clause.id}`,
        `${clause.id} · ${clause.title}`,
        [
          'Bộ phận kiểm duyệt đã đối chiếu bằng chứng, ngữ cảnh và lịch sử tài khoản.',
          ...clauseBasis(clause, version),
        ],
        effect,
      ),
    ),
    option(
      'duplicate',
      'Gửi nội dung lặp gây gián đoạn',
      [
        'Sau khi đối chiếu các lần gửi và ngữ cảnh, bộ phận kiểm duyệt xác nhận việc lặp lại nội dung đã gây gián đoạn thảo luận. Vui lòng không gửi lại cùng một nội dung liên tục.',
      ],
      effect,
    ),
    option(
      'burst',
      'Gửi dồn gây gián đoạn',
      [
        'Sau khi xem tần suất gửi cùng nội dung thực tế và ngữ cảnh, bộ phận kiểm duyệt xác nhận việc gửi dồn đã gây gián đoạn thảo luận. Tần suất cao riêng lẻ không phải căn cứ duy nhất để xử lý.',
      ],
      effect,
    ),
  ];
}

export function accountAppealReason(outcome: string, originalAction: string) {
  const decision = originalAction === 'BAN' ? 'cấm đăng bài và phản hồi' : 'cảnh cáo';
  const restore =
    originalAction === 'BAN'
      ? 'Nếu đây là lệnh cấm đang có hiệu lực, quyền đăng được khôi phục; một lệnh cấm khác, nếu có, vẫn được xét riêng.'
      : 'Cảnh cáo này không còn được tính là vi phạm còn hiệu lực. Các lệnh cấm khác, nếu có, không thay đổi.';
  const retain =
    originalAction === 'BAN'
      ? 'Lệnh cấm giữ thời hạn ban đầu; nếu đã hết hạn, kết quả này không cấm lại tài khoản.'
      : 'Cảnh cáo vẫn được lưu; kết quả này không áp dụng thêm lệnh cấm đăng.';
  return outcome === 'OVERTURNED'
    ? `Sau khi xem lại bằng chứng và thông tin yêu cầu xem xét lại, bộ phận kiểm duyệt chưa đủ căn cứ duy trì quyết định ${decision}. Yêu cầu xem xét lại được chấp nhận và quyết định này được hủy. ${restore} Các quyết định về nội dung không tự thay đổi.`
    : `Sau khi đối chiếu bằng chứng, quy tắc áp dụng và thông tin yêu cầu xem xét lại, bộ phận kiểm duyệt giữ nguyên quyết định ${decision} cùng lý do đã thông báo. ${retain} Các quyết định về nội dung được xét riêng.`;
}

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
        ...clauseBasis(cl, version),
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
