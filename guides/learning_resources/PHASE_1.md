# Learning Resources — Phase 1

## Phạm vi đã triển khai

Mô hình dữ liệu trong app `ling_ielts`, module `Ling Ielts`, dùng composition:

```mermaid
erDiagram
    "Learning Resource Type" ||--o{ "Learning Resource" : classifies
    "Learning Resource" ||--o| "Learning Material" : specializes
    "Learning Resource" ||--o| "Assessment Resource" : specializes
    "Learning Material Type" ||--o{ "Learning Material" : classifies
    "Assessment Type" ||--o{ "Assessment Resource" : classifies
    "Learning Resource" ||--o{ "Resource Skill Item" : skills
    "Learning Resource" ||--o{ "Resource Level Item" : programs
    "Learning Resource" ||--o{ "Resource Course Item" : courses
    "Learning Resource" ||--o{ "Resource Class Item" : classes
```

- 3 DocType nghiệp vụ; 4 danh mục chỉnh sửa được; 4 bảng liên kết con.
- Level tham chiếu `Program`; Class tham chiếu `Student Group`. Không tạo bản sao các thực thể Education.
- Danh mục khởi tạo bằng patch post-model-sync, idempotent, không chạy khi khởi động ứng dụng.
- Title, description, resource type/kind, status, sharing scope và các liên kết nhiều giá trị.
- Không thêm Tags, `student_access` hoặc bảng ACL riêng.

## Quyền và Share

- System Manager và Education Manager quản lý mô hình và danh mục, theo vai trò quản lý hiện có.
- Instructor tạo/quản lý tài liệu do mình sở hữu; chỉ đọc danh mục.
- Dùng DocPerm và Share/DocShare gốc. Hook chỉ bổ sung giới hạn an toàn.
- Trong Phase 1, Share chỉ hỗ trợ Read tới tài khoản quản lý đang hoạt động. Cấm Everyone và cấp Write/Submit/Share qua DocShare.
- Học viên/phụ huynh chưa được cấp quyền; không cho Share Draft tới người học. Phạm vi chia sẻ đầy đủ được thực hiện ở Phase 3, sau bảo vệ file ở Phase 2.
- Kết quả kiểm thử thực tế: Share có thể cấp Read dù hook document từ chối. Do đó phải kiểm tra việc tạo/cập nhật DocShare ngay tại `DocShare.validate`, không chỉ kiểm tra lúc đọc.
- `sharing_scope` và liên kết Course/Class là metadata, không tự cấp quyền.
- Share không tự cập nhật khi chuyển lớp. Chưa triển khai tự đồng bộ hoặc tự thu hồi theo lớp.

## Lifecycle và validation

- Draft và Archived được lưu; Published bị chặn rõ ràng cho đến Phase 2.
- Không cho phép xuất bản khi chưa có cơ chế kiểm tra Main Material/private file.
- Chặn tiêu đề rỗng, danh mục tắt, liên kết không hợp lệ/trùng, loại chuyên biệt không khớp.
- Không đổi nhóm tài liệu khi đã có bản ghi chuyên biệt mâu thuẫn.
- Unique Link `resource` ở mỗi DocType chuyên biệt; Link và quy tắc xóa tham chiếu dùng Frappe.

## Migration và kiểm thử thực tế

- Đã backup database site `school.localhost` trước migration (2026-12-12).
- `bench --site school.localhost migrate` thành công; patch `ling_ielts.patches.resource_catalogs` thành công.
- Test module: `ling_ielts.tests.test_resources`, dùng `IntegrationTestCase` của Frappe v16, savepoint/rollback mỗi test.
- Lệnh: `bench --site school.localhost run-tests --module ling_ielts.tests.test_resources --skip-before-tests`.
- Kết quả: **10 tests, OK**. `allow_tests` được bật tạm và khôi phục trong finally.
- Không kết hợp `--app` với module: test discovery đã ưu tiên app, import script test cũ có side effect và dừng do thiếu ngày sinh. Không sửa test cũ ngoài phạm vi.
- Chưa chạy toàn bộ regression suite; chưa kiểm thử UI bằng trình duyệt.
- Có cảnh báo deprecation `limit_page_length` từ đường gọi Frappe nội bộ của Share; không sửa core.

## Dùng thử mô hình

1. Quản lý mở `/desk/learning-resource` và tạo bản ghi.
2. Nhập Title, Resource Type, Skills/Levels nếu cần.
3. Chọn Center-wide; hoặc Course-specific kèm ít nhất một Course/Class được phép đọc.
4. Lưu Draft.
5. Tạo Learning Material hoặc Assessment Resource tương ứng, chọn Resource vừa lưu và phân loại.

Chưa có giao diện thư viện/portal hoặc upload riêng. Không coi việc tạo mô hình này là hoàn thành toàn bộ tính năng.

## Các giai đoạn chưa thực hiện

Phase 2: Learning Resource File, upload/replace, file-role, Main Material, private download/ZIP và đáp án có quyền Share độc lập.

Phase 3: Share cho học viên/phụ huynh, xác minh người nhận trong phạm vi giáo viên; lifecycle/query/API guards đầy đủ.

Phase 4–8: Gemini/MariaDB vector, semantic search, AI tools, Learning Plan và kiểm thử toàn luồng. Các quyết định còn mở về file limits, dimension, ranking và Plan lifecycle chưa bị hard-code.

Chưa commit hoặc push. Chờ duyệt Phase 1 trước khi chuyển giai đoạn tiếp theo.
