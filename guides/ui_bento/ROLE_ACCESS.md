# Giao diện và quyền theo vai trò

Mở `/desk/ling-ielts/ling-overview`. Sau khi thay đổi quyền cần đăng xuất/đăng nhập
lại hoặc Ctrl+Shift+R để nạp lại boot info, menu và permissions của Frappe.

## Bốn nhóm sử dụng

| Vai trò | Giao diện | Quyền nghiệp vụ chính |
|---|---|---|
| Quản lý — Education Manager | Tổng quan điều hành; tài khoản, lớp, lịch, học phí, đơn | Quản lý dữ liệu vận hành, duyệt chuyển lớp/đổi lịch, tạo tài khoản và gán bốn Role Profile của app |
| Giáo viên — Instructor | Không gian giảng dạy; lớp/học viên phụ trách, lịch, điểm danh, đánh giá, đơn | Xem dữ liệu được phân công; quản lý giờ rảnh của mình; chấm bài được giao; ghi điểm danh/đánh giá; gửi đề xuất chuyển cấp và đổi lịch |
| Học viên — Student | Hành trình học tập; hồ sơ/lớp/lịch/điểm/học phí của mình | Xem dữ liệu cá nhân; gửi đơn xin nghỉ; đồng ý/từ chối đề xuất chuyển cấp đang chờ; không sửa học phí hoặc điểm |
| Phụ huynh — Guardian | Đồng hành cùng con; hồ sơ đã liên kết | Xem lịch, kết quả, điểm danh, đơn và học phí của con được liên kết; không chấm điểm hoặc duyệt đơn |

Quản lý giáo dục **không** được cấp System Manager. Việc sửa định nghĩa Role Profile,
quyền hệ thống và tài khoản quản trị do System Manager/Administrator thực hiện.
Quản lý vẫn chọn được bốn Role Profile Ling IELTS trên form User, qua permlevel riêng.

Quy tắc nghiệp vụ cũ vẫn có hiệu lực: đơn xin nghỉ học viên do giáo viên phụ trách
lớp/buổi duyệt; quản lý chỉ xem nhóm đơn này. Giáo viên chỉ gửi đề nghị đổi lịch;
quản lý mới duyệt và Submit. Học viên chỉ phản hồi đề xuất chuyển cấp của mình,
không thay lớp đích, thông số tiền hoặc Submit chuyển lớp.

## Cách thực thi

- `setup_roles.py` đồng bộ bốn Role Profile; profile giáo viên chỉ có Instructor,
  không kèm Academics User/Accounts User/Accounts Manager.
- `role_setup.py` dùng native Custom DocPerm. Chỉ sửa các role được quản lý trong
  những DocType liên quan, giữ các rule của vai trò khác. Chạy lại không tạo rule lặp.
- `role_access.py` gắn `has_permission`, `permission_query_conditions`, kiểm tra
  quan hệ trước khi lưu và wrapper cho API điểm danh native. Mở URL trực tiếp hay
  gọi REST vẫn phải qua các kiểm tra này.
- Các hook native của Frappe/Education vẫn chạy cùng hook bổ sung; không sửa core.
- `role_ui.py` lọc Sidebar trong boot payload và cung cấp persona cho dashboard.
  Dashboard, menu, thao tác nhanh và một số control biểu mẫu phản ánh quyền server.
- `ling_role_forms.js` khóa trường không được sửa và ẩn thao tác không phù hợp.
  Lớp UI này không thay thế kiểm tra quyền phía server.

Instructor liên kết tài khoản qua `custom_email` hoặc `Employee.user_id` nếu có.
Lớp được phân công lấy từ Student Group Instructors. Học viên trong lớp phải có
dòng Student Group Student đang active. Student liên kết qua `user`/email;
Guardian liên kết qua `Guardian.user` và bảng Student Guardian. Tên giống nhau
không tạo ra quyền truy cập.

Tài khoản chưa có liên kết hoặc phân công sẽ thấy dữ liệu rỗng trong phần tương ứng.
Tài khoản có vai trò quản lý được ưu tiên giao diện quản lý; kế tiếp là giáo viên,
học viên, phụ huynh. Liên kết giám hộ đã có vẫn được tôn trọng khi đọc hồ sơ học viên.

Hai tùy chỉnh metadata bằng Property Setter:

- Student Group `students` dùng permlevel 1: học viên/phụ huynh thấy thông tin lớp
  của mình nhưng bảng toàn bộ học viên trong lớp được native API trả về rỗng.
- User `role_profiles`/`role_profile_name` dùng permlevel 2: Education Manager chỉ
  được gán profile nghiệp vụ của app. Bảng raw roles/API credentials vẫn thuộc
  permlevel quản trị riêng. Phía server chặn profile chứa quyền quản trị hệ thống.

Không đổi kiểu dữ liệu hoặc thêm cột nghiệp vụ. Không đổi mật khẩu các tài khoản mẫu.
Các tài khoản DEMO hiện có giữ nguyên địa chỉ đăng nhập.

## Sao lưu và đồng bộ

Cấu hình ban đầu được lưu tại đường dẫn riêng của site:
`sites/school.localhost/private/code_backups/ling_role_permissions_before_v1.json`.
Tệp chứa snapshot Custom DocPerm trong phạm vi triển khai, role profiles, các vai trò
giáo viên và property setters liên quan; không đưa tệp này lên Git. Đây là bằng chứng
đối chiếu cấu hình, không phải script tự động khôi phục toàn bộ site.

Từ thư mục repo:

```powershell
.\sync_custom.ps1
docker restart devcontainer-example-frappe-1
```

Hook `after_migrate` áp dụng lại cấu hình để người pull repo có cùng chính sách.
Sau thay đổi role/profile cần nạp lại phiên đăng nhập. Không gán đồng thời các
profile quản lý và giáo viên khi muốn kiểm thử quyền của riêng giáo viên.

## Kiểm thử

Các bộ kiểm thử chạy bằng Python của bench, từ thư mục `sites`:

```powershell
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /workspace/development/frappe-bench/apps/ling_ielts/ling_ielts/tests/test_role_access.py
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /workspace/development/frappe-bench/apps/ling_ielts/ling_ielts/tests/role_http_smoke.py
```

Suite quyền dùng dữ liệu DEMO có sẵn và các fixture tạm, rollback sau từng test.
Fixture phụ huynh chỉ tồn tại trong test, chưa tạo tài khoản phụ huynh DEMO lâu dài.
HTTP smoke dùng bốn tài khoản mẫu đã có, đọc credentials trong thư mục private,
không in mật khẩu và không tạo chứng từ nghiệp vụ.

Các ca gồm chặn đọc/sửa User khác, chặn tạo User trái quyền, chặn tự nâng role,
cho sửa tên cá nhân, giới hạn lớp/học viên/giờ rảnh, chặn giáo viên tự duyệt đổi lịch,
cho học viên phản hồi chuyển cấp nhưng cấm sửa tiền, phụ huynh chỉ thấy con liên kết,
ẩn roster lớp, quản lý gán được profile nghiệp vụ, chấm bài đầu vào được phân công.

Kết quả đã chạy ngày 09/12/2026:

| Bộ kiểm thử | Kết quả |
|---|---|
| Quyền theo vai trò | 18/18 đạt |
| Workflow safety | 13/13 đạt |
| Dashboard | 7/7 đạt |
| AI backend hồi quy | 30/30 đạt; LLM giả lập |
| Điều kiện giám hộ theo tuổi | 2/2 đạt |
| HTTP | Bốn tài khoản DEMO đăng nhập thành công, menu/persona đúng; truy cập User khác và tạo User trái quyền bị chặn |

Đã xem màn hình Assessment Result và dashboard học viên trên browser thật:
chỉ có kết quả của học viên đăng nhập, không có nút Add Assessment Result,
dashboard dùng tiêu đề Hành trình học tập và thao tác nhanh gửi đơn nghỉ.
Dữ liệu fixture tạm đã được rollback; không còn tài khoản/Guardian RBAC thử nghiệm.

Chưa tạo phụ huynh DEMO lâu dài. Phụ huynh được kiểm thử bằng fixture liên kết
trên DB thật rồi rollback. Cần chuẩn bị Guardian/User và liên kết con trước khi
nghiệm thu bằng tài khoản phụ huynh thực tế.

Mã UI và phân quyền được quản lý cùng custom app; thông tin đăng nhập và snapshot
cấu hình riêng của site không nằm trong commit.
