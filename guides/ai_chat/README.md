# Trang chat AI Ling IELTS

## Truy cập

- Trong Desk: **Trợ lý AI** trên thanh điều hướng, hoặc `/desk/ling-ielts/ling-ai-chat`.
- Trong cổng học viên/phụ huynh: liên kết **Trợ lý AI**, hoặc `/ling-assistant`.
- Bắt buộc đăng nhập. Khách không đăng nhập được chuyển về trang đăng nhập.
- Administrator, quản lý, giáo viên, học viên và phụ huynh có cùng các thao tác chat nhưng phạm vi dữ liệu theo quyền server.

## Bật dịch vụ thật

1. Đăng nhập bằng Administrator hoặc tài khoản có System Manager.
2. Mở `/desk/ling-ai-settings` từ liên kết **Cài đặt AI** trên trang chat.
3. Nhập API key DeepSeek và mã model thực sự được tài khoản dịch vụ cấp quyền.
4. Bật **Bật trợ lý AI**, lưu và tải lại trang chat.

Khóa dùng trường Password của Frappe và chỉ được giải mã ở backend. Không gửi API key qua chat, đưa vào Git hoặc trả về bootstrap. Cấu hình site `ling_ai_*` cũ vẫn được hỗ trợ; bật AI ở một trong hai nguồn cấu hình sẽ cho phép dịch vụ. Muốn tắt hoàn toàn, tắt cả cấu hình site cũ nếu có.

Khi chưa bật dịch vụ hoặc thiếu khóa, giao diện khóa nút gửi, giải thích lý do và vẫn cho xem lịch sử. Giao diện không tạo câu trả lời giả lập. Luồng gọi DeepSeek thật cần tài khoản dịch vụ hợp lệ, kết nối mạng và model hỗ trợ tool calling.

## Hội thoại và quyền dữ liệu

- Tạo hội thoại mới, xem lại lịch sử và tiếp tục hội thoại của chính tài khoản.
- Nhấn Enter để gửi; Shift+Enter để xuống dòng. Yêu cầu gửi có mã chống gửi trùng.
- Trạng thái xử lý và kết quả lấy qua API polling. Đổi hội thoại không trộn kết quả sang hội thoại khác.
- Dữ liệu ERP được kiểm tra ở backend theo vai trò và quan hệ học viên/lớp.
- Các lượt có nguồn không còn được phép xem sẽ bị che trong lịch sử.
- Văn bản người dùng và câu trả lời được hiển thị như text, không thực thi HTML.
- Trợ lý không duyệt đơn, cập nhật điểm, thu tiền hoặc sửa hồ sơ nghiệp vụ.
- System Manager cấu hình dịch vụ; Education Manager và các vai trò học tập không đọc/sửa cấu hình API key.

Các trường payload/sources của tin nhắn vẫn được giữ ở permlevel 1. Chỉ hàm lưu nội bộ, sau khi kiểm tra chủ hội thoại và managed-write context, ghi được nội dung; không cấp quyền sửa thẳng các trường này cho mọi vai trò.

## Triển khai và kiểm thử

Chạy `sync_custom.ps1` để migrate Page, singleton Cài đặt AI và nạp assets, sau đó tải lại trình duyệt. Không cần restore database backup.

Kiểm tra backend:

```sh
bench --site school.localhost execute ling_ielts.tests.test_ai_chat_ui.run
```

Bộ kiểm tra gồm 36 ca (6 ca giao diện/API và 30 ca backend), có kiểm tra năm nhóm tài khoản, lịch sử riêng, chống đọc hội thoại người khác, quyền cấu hình và vòng gửi/nhận với provider mock. Dữ liệu kiểm thử được rollback; không gọi provider bên ngoài. Đây không phải bằng chứng đã kiểm thử DeepSeek thật khi chưa cấu hình tài khoản dịch vụ.
