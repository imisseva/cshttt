# Ling IELTS — Design System và báo cáo đồng bộ UI

## Tham chiếu và audit

Tin nhắn yêu cầu không đính kèm bản thiết kế mới. Chuẩn sử dụng là Dashboard/AI đã thống nhất trước đó: Inter, nền xám, card trắng bo góc, chữ tối, lime làm điểm nhấn; sky/mint/yellow dành cho các nhóm thông tin.

Audit phát hiện:

- Desk có theme nhưng chỉ bật ở `/desk/ling-ielts`; generic DocType routes quay về mặc định.
- Portal chứa gần 900 dòng CSS trong HTML, dùng primary xanh dương và radius nhỏ khác Dashboard.
- AI chat và Learning Hub có các bảng màu/font/button/spacing riêng.
- Focus/reduced-motion/loading/error không đồng nhất giữa các surface.

Không có dữ liệu hoặc thành phần giả được thêm vào để làm đẹp màn hình.

## Cấu trúc sau chỉnh sửa

1. `public/css/design_tokens.css`: nguồn chuẩn cho màu, font, type scale, spacing, radius, elevation, focus, motion, sidebar width và control height.
2. CSS từng surface giữ layout/geometry đặc thù, tham chiếu token thay vì tự khai báo bảng màu.
3. `public/css/shared_components.css`: chung cho component tương đương giữa Desk, Portal, AI và Hub; có namespace, không ghi đè core source.
4. Desk bundle nạp tokens → layout/theme hiện có → shared components. Các trang standalone nạp cùng thứ tự qua stylesheet links có version để tránh cache cũ.
5. `web_include_css` đưa tokens/shared components vào website template chuẩn; native login được skin giới hạn ở `.for-login`.

## Token contract

| Nhóm | Chuẩn |
|---|---|
| Surface | bg / surface / subtle / hover |
| Content | ink / muted / line / line-strong |
| Accent | lime, accent-soft, sky, mint, yellow |
| State | info, success, warning, danger: foreground + background riêng |
| Typography | LinG Inter có sẵn trong assets Frappe, fallback system; type scale dùng `--ds-text-*` |
| Spacing | `--ds-space-*`; các khoảng cách thông dụng được chuyển sang token |
| Radius | card 22px, dialog 24px, controls 12px, action pills 999px |
| Elevation | shadow-sm cho card, shadow-float cho popup/dialog |
| Interaction | focus ring tương phản, transition ngắn; reduced-motion tắt chuyển động |
| Responsive | layout riêng theo breakpoint; control touch chính 44px trên mobile |

Kích thước layout như grid columns, chiều cao chart, độ rộng table và illustration geometry vẫn được giữ tại component. Không ép tất cả màn hình có cùng một layout hoặc đổi thứ tự thao tác.

## Coverage

| Surface/component | Trước | Sau |
|---|---|---|
| Desk sidebar/nav/list/form | Có thể mất theme khi đổi route | Scope toàn `/desk` và `/app`, giữ route/permission gốc |
| Dashboard/KPI/chart | Palette riêng, font hard-code | Palette/type/spacing tham chiếu token; giữ số liệu và series nghiệp vụ |
| Portal và các tab lịch/điểm/nghỉ/học phí | CSS inline khối lớn, primary xanh | CSS layout riêng, cùng màu/radius/font; không sửa tab handlers |
| Tables/reports/filter/pagination | Một phần theo core mặc định | Header/border/type/actions đồng bộ bằng scoped component skin |
| Modal/dropdown/date picker/toast | Radius/elevation khác nhau | Token chung; dialog Portal được giới hạn trong viewport |
| AI chat standalone/embedded | Bảng màu riêng | Alias về cùng token, giữ welcome cards và composer |
| Library/Plan list/detail/editor | Header/card/button độc lập | Shared skin, logo sẵn có, active nav, focus/empty/error/loading |
| Login native | Mặc định | Card/button dùng cùng token qua web hook |

Không sửa API, response shape, DocType JSON/schema, business controller, role/workflow hoặc dữ liệu thật trong đợt UI này.

## Accessibility và responsive

- Focus-visible rõ, có cùng màu focus; giữ nguyên keyboard và control native.
- Learning Hub có aria-busy/aria-live và role alert; error xóa trạng thái busy.
- Navigation active dùng aria-current; controls mobile chính đủ chiều cao chạm.
- Giữ display/hidden/disabled và logic quyền hiện có; không mở component đang bị ẩn bởi permission.
- Reduced-motion chung; table được phép cuộn ngang thay vì ép cột chồng lên nhau.
- Empty/error sử dụng state colors và khoảng trắng chung, không giả số liệu.

## File thay đổi

Trong app `frappe_docker/development/frappe-bench/apps/ling_ielts/ling_ielts`:

- Mới: `public/css/design_tokens.css`, `shared_components.css`, `ling_portal.css`.
- Cập nhật: `public/css/ling_ui.css`, `ling_chat.css`, `learning_hub.css`.
- Cập nhật: `public/ling_ui.bundle.scss`, `public/js/ling_ui.js`, `public/js/learning_hub.js`.
- Cập nhật: `www/ling-portal.html`, `ling-assistant.html`, `learning-resources.html`, `learning-plans.html`.
- `hooks.py`: chỉ bổ sung web stylesheet includes trong phạm vi UI; các hook nghiệp vụ từ công việc trước vẫn giữ nguyên.
- Hướng dẫn: file này.

Workspace đã có thay đổi các phase trước và `start.ps1` trước khi bắt đầu audit. Chúng không phải thay đổi UI mới và không bị hoàn tác/commit tự động.

## Kiểm chứng thực tế

- `bench build --app ling_ielts`: thành công; CSS/RTL bundle được tạo qua build chuẩn, không sửa dist thủ công.
- Node syntax check cho JS thay đổi: đạt.
- Kiểm tra tham chiếu design tokens: không có biến `--ds-*` chưa định nghĩa.
- So sánh inline scripts của Portal với HEAD: không đổi logic JavaScript.
- `git diff --check`: đạt; cảnh báo CRLF từ các file công việc trước không phải lỗi chức năng.
- 107 test hồi quy đạt: learning features 37, resource model 10, files 19, AI backend 30, AI chat UI contracts 6, teaching UI 5.
- Fixtures rollback, allow_tests được khôi phục. Không chạy migrate hoặc đổi schema trong task UI.
- Browser: kiểm tra Portal desktop 1440×900, mobile 390×844, form xin nghỉ mở/hủy, library/empty state và AI chat mobile/disabled. Không gửi đơn hoặc tạo dữ liệu để kiểm tra style.
- AI chat trong lượt browser không ghi nhận console error. Không coi kết quả đó là kiểm tra console mọi route.
- Viewport test đã reset về kích thước ban đầu.

## Giới hạn nghiệm thu còn lại

- Chưa có reference mới để đối chiếu pixel-perfect; dùng ngôn ngữ thiết kế đã tồn tại làm chuẩn, không tự chuyển sang gradient/glassmorphism.
- Browser hiện đăng nhập học viên; chưa kiểm tra trực quan đầy đủ Desk của quản lý và mọi DocType/dialog ở mọi role. Build và test backend không thay thế visual UAT đó.
- Các app frontend độc lập ngoài custom app (ví dụ Education Vue portal), print/PDF/email và third-party widgets không được tuyên bố đã tái thiết kế toàn bộ. Không sửa core để ép theme.
- Các inline layout styles của Portal còn được giữ để không làm thay đổi hành vi/geometry. Token/common components là nguồn theme; không tuyên bố đã refactor toàn bộ legacy markup thành component framework mới.
- Chưa đo Lighthouse, audit WCAG đầy đủ hoặc tất cả trình duyệt; không khẳng định không còn mọi lỗi layout.
- Build báo Browserslist/caniuse-lite cũ; không tự nâng dependency trong một task chỉ chỉnh UI.

Chưa commit/push. Hướng kiểm tra tiếp theo: cung cấp reference chính xác và visual UAT các role quản lý/giáo viên với dữ liệu hiện có, không thay đổi quyền để vượt giới hạn kiểm tra.
