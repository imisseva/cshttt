# Giao diện tiếng Việt — Ling IELTS

## Phạm vi

Dùng cơ chế dịch gốc của Frappe: `ling_ielts/translations/vi.csv`, bổ sung và ghi đè
các thuật ngữ tiếng Việt của Frappe/ERPNext/Education. Không thay chữ bằng cách
quét DOM; không đổi tên DocType, fieldname, mã bản ghi, role ID hoặc giá trị lưu
trong Select. Bản dịch có hiệu lực ở Desk của site khi tài khoản chọn tiếng Việt.
Các ứng dụng có cùng thuật ngữ trên site cũng nhận bản dịch này.

| Thuật ngữ gốc | Hiển thị tiếng Việt |
|---|---|
| Student / Instructor / Guardian | Học viên / Giáo viên / Người giám hộ |
| Student Group / Program / Course | Lớp học / Cấp độ IELTS / Môn học |
| Program Enrollment / Course Schedule | Ghi danh khóa học / Lịch buổi học |
| Assessment Plan / Assessment Result | Kế hoạch kiểm tra / Kết quả kiểm tra |
| Fees / Fee Structure / Payment Entry | Phiếu học phí / Biểu phí / Phiếu thu, chi |
| User / Role / Role Profile | Tài khoản / Vai trò / Nhóm vai trò |
| Save / Submit / Cancel | Lưu / Xác nhận / Hủy |
| Draft / Submitted / Cancelled | Bản nháp / Đã xác nhận / Đã hủy |
| Search / Filters / Created On | Tìm kiếm / Bộ lọc / Ngày tạo |

“Xác nhận” là thao tác **Submit** của Frappe. Các trạng thái duyệt riêng của đơn
nghiệp vụ vẫn được xử lý theo workflow; bản dịch không tự động duyệt chứng từ.
Tên môn như “IELTS Listening”, tên người dùng và dữ liệu đã nhập không tự dịch.
Tên thương hiệu, API, URL và thuật ngữ kỹ thuật cần tra cứu được giữ nguyên.

## Áp dụng và tùy chọn tài khoản

Hook `localization.enable_vietnamese_once` chạy sau migration của custom app:

- Chọn `vi` làm ngôn ngữ mặc định của site.
- Chuyển tài khoản đang hoạt động có vai trò Education Manager, Instructor,
  Student, Guardian và Administrator từ ngôn ngữ trống/`en` sang `vi`.
- Giữ lựa chọn ngôn ngữ khác; tài khoản không thuộc các vai trò trên không bị đổi.
- Lưu cấu hình ngôn ngữ cũ ở
  `sites/school.localhost/private/code_backups/language_before_vi_v1.json`.
  Đây là tệp riêng của site, không đưa vào Git.
- Ghi marker `ling_vietnamese_ui_v1` vào DefaultValue. Các lần migration sau
  không ép lại ngôn ngữ người dùng đã chủ động chọn.

Đồng bộ bằng `sync_custom.ps1`, sau đó tải lại trang. Nếu phiên cũ vẫn giữ bộ từ
điển tiếng Anh, đăng xuất rồi đăng nhập lại. Có thể tự chọn **Ngôn ngữ → Tiếng Việt**
trong cài đặt tài khoản; quản trị viên có thể chọn trong biểu mẫu **Tài khoản**.
Tài khoản mới nên để ngôn ngữ trống để dùng mặc định site hoặc chọn `vi`.

## Bổ sung bản dịch

Mỗi dòng CSV gồm `chuỗi gốc,bản dịch`, UTF-8, không có header. Giữ nguyên các
placeholder `{0}`, `{1}` và HTML khi có. Không dịch fieldname hay giá trị dữ liệu
trong DB. Thêm dòng đúng nguyên văn nhãn do Frappe đưa qua `__`/`frappe._`.

Sau thay đổi chạy `bench --site school.localhost clear-cache`; build lại
`ling_ielts` nếu sửa nhãn được viết trong JavaScript. Đăng nhập mới nạp từ điển
qua boot native. Những phần chưa có chuỗi dịch hoặc chưa gọi hàm dịch trong
ứng dụng nguồn có thể vẫn còn tiếng Anh và cần xử lý riêng trong custom app.

## Kiểm tra ngày 09/12/2026

- 367 mục CSV hợp lệ, không trùng khóa, giữ đủ placeholder; tất cả được nạp đúng
  qua bộ hợp nhất từ điển gốc của Frappe.
- Site và các tài khoản demo dùng `vi`. Kiểm tra chạy lại migration không ghi đè
  lựa chọn `en` riêng của người dùng; thay đổi thử được rollback.
- Metadata `First Name`, Link tới `Instructor` và các giá trị lưu
  `Present/Absent/Leave` vẫn giữ nguyên.
- HTTP smoke bốn tài khoản demo đạt: dashboard/menu theo vai trò, giới hạn đọc
  tài khoản khác và chặn tạo User trái quyền vẫn hoạt động.
- Browser thật: kiểm tra Tổng quan, Student List và Student Form của học viên;
  sidebar, bộ lọc, cột, tab và trường thông tin hiển thị tiếng Việt.
- Khi mở Student Form bằng học viên, ứng dụng nguồn có thông báo không đủ quyền
  với `Education Settings`; hồ sơ vẫn hiển thị. Đây là yêu cầu đọc cấu hình riêng
  cần rà soát ở phần phân quyền, không cấp thêm quyền qua bản dịch.
- Build cuối xuất đủ JS/CSS bundle, không có lỗi build.
