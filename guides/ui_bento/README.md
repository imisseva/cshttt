# Giao diện Bento — Ling IELTS

## Mở ứng dụng

Dashboard: **http://localhost:8000/desk/ling-ielts/ling-overview**.
Phần giao diện và quyền khác nhau giữa quản lý/giáo viên/học viên/phụ huynh được
mô tả tại [ROLE_ACCESS.md](ROLE_ACCESS.md).
Các thuật ngữ và cài đặt tiếng Việt được mô tả tại [VIETNAMESE.md](VIETNAMESE.md).
Sidebar có **Tổng quan** và **Tất cả nghiệp vụ**. Workspace cũ được giữ lại cùng
toàn bộ liên kết nghiệp vụ và thêm lối vào dashboard. Đăng nhập bằng tài khoản Desk
hiện có; giao diện chỉ cung cấp số liệu và lối tắt phù hợp với quyền của tài khoản.

## Audit và phạm vi

Đã đối chiếu app và site: Frappe 16.55.2, ERPNext 16.54.0, Education 16.0.1.
Trước thay đổi, `ling_ielts` dùng Workspace, Sidebar và các List/Form native;
chưa có trang tổng quan riêng hoặc design tokens dùng chung. Assets nghiệp vụ
được gắn qua `doctype_js`. Các script và controller này được giữ nguyên.

Không có ảnh tham chiếu trong tệp đính kèm của yêu cầu UI này. Thiết kế dựa trên
bảng màu và mô tả Bento/Pastel/Modern SaaS được cung cấp, không tuyên bố đã đối
chiếu pixel với một ảnh không được cung cấp.

Thay đổi nằm hoàn toàn trong custom app. Không sửa Frappe, ERPNext, Education.
Bản Bento ban đầu giữ nguyên quyền; cập nhật tiếp theo theo yêu cầu đã tách quyền
theo vai trò, xem ROLE_ACCESS.md. Các quy tắc nghiệp vụ/workflow vẫn giữ nguyên. Page mới là metadata
native; migration cập nhật Page/Sidebar/Workspace, không thêm bảng nghiệp vụ.
Theme áp dụng khi route ở shell Ling IELTS hoặc trang `ling-overview`.
Portal riêng của Education (`/edu-portal`) không thuộc shell này.

## Thiết kế và chức năng

- Lưới dashboard 12 cột: hero Lime, lịch tiếp theo Sky, KPI hồ sơ/lớp,
  thẻ công việc Yellow, biểu đồ tuần, thao tác nhanh Mint, timeline và các phân hệ.
- Lịch tuần trước/sau, chọn ngày từ cột hoặc date picker, về hôm nay, làm mới dữ liệu.
- Tìm phân hệ có/không dấu; lối tắt tạo mới chỉ hiện khi có quyền Create.
- API trả số liệu từ dữ liệu hiện có, không tạo KPI, biểu đồ hoặc bản ghi mẫu.
- List/Form native nhận cùng tokens, phân nhóm thông tin, tab, input, bảng con,
  nút pill, badge, filter, modal, dropdown, report/data table và empty state.
- Sidebar native vẫn có tìm kiếm, thông báo, avatar, thu gọn/mở rộng và các menu
  theo quyền. Active menu được nhấn Lime.
- Inter Variable được tải từ assets có sẵn của Frappe; không gọi Google Fonts
  hoặc tải thêm thư viện frontend. Icon SVG nét mảnh đồng nhất.
- Entrance, hover và counter khoảng 150–360 ms; skeleton chỉ hoạt động khi tải.
  `prefers-reduced-motion` tắt animation/transition; focus bàn phím được giữ khi
  đổi ngày/tuần. Sơ đồ dữ liệu không phụ thuộc thư viện chart bên ngoài.

Các màn hình native được nâng cấp bằng lớp trình bày dùng chung; không xây lại
controller cho từng DocType. Search, sort, filter, submit, cancel, validate,
field dependencies và permission vẫn do Frappe và các script nghiệp vụ xử lý.

## Dữ liệu và quyền

`ling_ielts.api.dashboard.get_overview(date)` là API chỉ đọc. Nó xác minh tài khoản,
dùng `frappe.has_permission`, `get_permitted_fields`, `frappe.get_list`, sau đó
kiểm tra lại từng document. Quan hệ học viên/lớp/giáo viên tái sử dụng kiểm tra
truy cập sẵn có của app; không cần bật AI hoặc gọi DeepSeek.

Nguồn gồm Student, Student Group đang hoạt động, Course Schedule theo tuần,
Level Transfer Request, Instructor Reschedule Request và Student Leave Application
ở trạng thái Chờ duyệt. Menu lấy từ Sidebar nguồn và lọc quyền Read/Create.
Không trả số điện thoại, email học viên hoặc link họp trực tuyến vào dashboard.

Số liệu có phạm vi theo quyền truy cập, không phải tổng toàn trung tâm. Không có
quyền khác với kết quả 0. Truy vấn giới hạn 200 bản ghi/nhóm, hiển thị dấu `+`
và chú thích khi chạm giới hạn. Hàng đợi chỉ hiện tối đa 6 đơn. Biểu đồ chỉ tính
buổi học có thể truy cập trong tuần đang chọn. KPI lớp là lớp chưa bị Disabled.
Các chỉ số không thay thế báo cáo quản trị đầy đủ trên tập dữ liệu lớn.

## Tệp thay đổi

Đường dẫn bên dưới tương đối với `frappe_docker/development/frappe-bench/apps/ling_ielts/`:

| Tệp | Vai trò |
|---|---|
| `ling_ielts/hooks.py` | Gắn bundles và đổi lối vào app sang Tổng quan |
| `ling_ielts/api/dashboard.py` | API tổng quan chỉ đọc, lọc quyền và giới hạn |
| `ling_ielts/public/css/ling_ui.css` | Tokens, shell, dashboard, native view, responsive, reduced motion |
| `ling_ielts/public/js/ling_ui.js` | Scope theo route, icon, escape, href dùng chung |
| `ling_ielts/public/js/ling_dashboard.js` | Render dữ liệu, đổi tuần/ngày, tìm kiếm, trạng thái tải/lỗi |
| `ling_ielts/public/ling_ui.bundle.js` | Entry JavaScript native Frappe |
| `ling_ielts/public/ling_ui.bundle.scss` | Entry stylesheet native Frappe |
| `ling_ielts/ling_ielts/page/ling_overview/` | Page metadata và lifecycle native |
| `ling_ielts/ling_ielts/sidebar/ling_ielts/ling_ielts.json` | Hai lối vào Tổng quan/Workspace |
| `ling_ielts/ling_ielts/workspace/ling_ielts/ling_ielts.json` | Shortcut Tổng quan |
| `ling_ielts/tests/test_dashboard.py` | Kiểm thử dữ liệu và quyền trên Frappe |
| `ling_ielts/tests/dashboard_http_smoke.py` | Smoke HTTP bằng tài khoản DEMO, không in mật khẩu |
| `.gitignore` | Bỏ qua dist sinh bởi asset builder |

Bundles có tên chứa hash do Frappe tạo để tránh dùng lại bản CSS/JS cũ từ cache.
Không đưa `public/dist/`, site config, credentials hoặc database export vào Git.

## Đồng bộ và kiểm thử

Từ thư mục gốc repo trên môi trường Docker hiện tại:

```powershell
.\start.ps1
.\sync_custom.ps1
docker restart devcontainer-example-frappe-1
```

Xem log build: phải có cả `ling_ui.bundle.<hash>.js` và
`ling_ui.bundle.<hash>.css`, không có `ERROR`/`Build failed`. Builder hiện tại có
thể vẫn trả exit code 0 khi plugin CSS lỗi; cần kiểm tra nội dung log.
Sau đồng bộ mở lại trang hoặc Ctrl+Shift+R.

```powershell
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /workspace/development/frappe-bench/apps/ling_ielts/ling_ielts/tests/test_dashboard.py
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /workspace/development/frappe-bench/apps/ling_ielts/ling_ielts/tests/dashboard_http_smoke.py
```

HTTP smoke cần các tài khoản DEMO đã có trong site và file credentials riêng tại
`sites/school.localhost/private/code_backups/demo_access.json`. Không sao chép file
này vào repo. Kiểm thử không tạo/sửa/xóa hồ sơ nghiệp vụ.

Kết quả đã chạy ngày 09/12/2026:

- `test_dashboard.py`: **7/7 đạt** — Guest, ngày không hợp lệ, quyền native,
  field bị ẩn, quyền document, giới hạn dữ liệu và tuần thực tế.
- `test_workflow_safety.py`: **13/13 đạt**.
- `test_student_guardian.py`: **2/2 đạt**.
- HTTP smoke: Guest bị chặn; quản lý, hai giáo viên và học viên gọi API thành công;
  từng document và menu trả về được đối chiếu quyền tài khoản.
- Đã mở browser thật để rà soát dashboard, đổi tuần, tìm phân hệ, Student List,
  Student Form, Level Transfer Request, Standard Report của Student, Workspace và
  dialog native; không có lỗi JavaScript trong log browser được kiểm tra.
- Responsive tại 320/390/768/1440 px; dashboard không tràn ngang ở các kích thước
  đã kiểm tra. Form chuyển cấp độ được kiểm tra thêm ở 390 px. Đã sửa nhãn KPI
  bị ép trên tablet bằng layout nội bộ và container query theo chiều rộng thực.
- Chuyển sang `/desk/education` xác nhận `ling-ui` được gỡ khỏi body; trở lại
  shell Ling IELTS thì theme được áp dụng lại. Thu gọn/mở rộng Sidebar native hoạt động.
- Build cuối xuất thành công cả CSS/JS có hash; font và assets phục vụ từ local.

## Kiểm tra tiếp khi nghiệm thu

Không tự chấm điểm chất lượng thị giác hoặc tuyên bố hoàn tất mọi màn hình chỉ từ
CSS. Cần nghiệm thu thêm các report ít sử dụng, app settings và bộ dữ liệu lớn
theo từng vai trò. Không thay đổi hoặc submit chứng từ tài chính trong visual review.
Chưa có ảnh tham chiếu gốc để so sánh chính xác.

Mã nguồn UI, phân quyền, bản dịch và tài liệu nằm trong custom app và thư mục này.
Các thay đổi cấu hình máy cá nhân, dữ liệu mẫu và tài liệu phân tích ngoài phạm vi
được giữ riêng khi commit; không đưa thông tin đăng nhập vào Git.
