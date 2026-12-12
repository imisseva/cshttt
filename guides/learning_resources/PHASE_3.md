# Learning Resources — Phase 3: Share và phân quyền

## Cơ chế đã triển khai

Sử dụng **Role Permission Manager + DocShare gốc của Frappe**. Không thêm `student_access`, checkbox quyền hay bảng ACL riêng.

| Người dùng | Quyền |
|---|---|
| System Manager / Education Manager | Quản lý tài liệu không phụ thuộc chủ sở hữu; quản lý Share |
| Instructor | Quản lý tài liệu của mình; gắn thêm lớp/môn trong phạm vi phân công; cấp Read cho người nhận hợp lệ |
| Student | Đọc tài liệu Published được Share cụ thể; không tạo/sửa/xóa/chia sẻ lại |
| Guardian | Có quan hệ với học viên đang hoạt động và được Share riêng; không kế thừa Share của con |
| Guest | Không có quyền truy cập tài liệu/file |

Danh mục phân loại được cấp Read để người học hiển thị/filter metadata. Quyền Read trên DocType nghiệp vụ luôn đi cùng điều kiện theo bản ghi, không mở toàn bộ thư viện.

```mermaid
flowchart TD
    A[Người dùng đã đăng nhập] --> B{Quản lý hoặc giáo viên sở hữu?}
    B -- Có --> C[Quyền quản lý theo Role và User Permission]
    B -- Không --> D{Published và có DocShare tài liệu?}
    D -- Không --> X[Từ chối]
    D -- Có --> E{Tài khoản hoạt động và có hồ sơ học viên / quan hệ con?}
    E -- Không --> X
    E -- Có --> F{File là Answer Key?}
    F -- Không --> G[Đọc metadata và tải file hiện tại]
    F -- Có --> H{Có DocShare riêng trên bản ghi file?}
    H -- Không --> X
    H -- Có --> G
```

## Phạm vi cấp Share

- **Center-wide không tự cấp quyền cho toàn trung tâm.** Quản lý có thể chọn học viên đang hoạt động; giáo viên vẫn bị giới hạn theo lớp mình được phân công.
- **Course-specific:** nếu có Classes, dùng chính danh sách lớp đó làm phạm vi. Nếu không có Classes, dùng Courses.
- Với lớp chưa có Course trực tiếp, đối chiếu môn trong `Program Course` của Program hiện có. Không tạo Level/Class/Course mới để giải quyết phân quyền.
- Giáo viên chỉ cấp Share cho học viên đang có dòng roster active trong lớp đang hoạt động mình được phân công, hoặc phụ huynh liên kết với những học viên đó.
- Ánh xạ giáo viên dùng `Instructor.custom_email` hoặc `Employee.user_id`, nhất quán với code hiện có.
- Parent dùng helper quan hệ hiện có, hỗ trợ `Guardian.user` và email fallback khi chưa có User Link.
- Phạm vi chỉ được kiểm tra lúc cấp Share mới; quan hệ lớp không tự tạo Share và chuyển lớp không tự sửa/xóa danh sách Share đã cấp. Đây là quyết định đã thống nhất.
- Không hỗ trợ Everyone, cấp Write/Submit/Share tiếp, Share bản ghi chuyên biệt cho learner hoặc Share trực tiếp File gốc.
- Danh sách người nhận trong dialog lấy từ phạm vi hợp lệ, không mở toàn bộ User directory cho giáo viên.

## Quyền đáp án

1. Share `Learning Resource` cho tài khoản học viên/phụ huynh.
2. File thông thường thừa hưởng quyền đọc từ tài liệu chính.
3. Muốn mở đáp án, Share riêng **Read** trên `Learning Resource File` có vai trò Answer Key cho chính tài khoản đó.
4. Share đáp án khi người nhận chưa có Share tài liệu chính bị từ chối.
5. Thu hồi Share tài liệu chính sẽ thu hồi cả các Share file riêng của tài khoản đó. Thu hồi riêng đáp án không mất quyền đọc tài liệu chính.

Đây là Share theo tài khoản. Share cho con không tự mở cho phụ huynh và ngược lại; không có bảng quyền gắn từng con với từng grant.

## Lifecycle và thu hồi an toàn

Frappe v16 có fallback DocShare sau hook `has_permission`, và shared documents được OR vào query conditions. Vì vậy chỉ trả về False trong hook không đủ để chặn một grant không hợp lệ.

- Kiểm tra mọi grant ở `DocShare.validate`, kể cả gọi endpoint Share gốc.
- Share cho người học chỉ được tạo khi Published.
- Khi chuyển về Draft/Archived, xóa các grant của người học/phụ huynh và file liên quan trong cùng transaction. Publish lại không tự khôi phục grant cũ.
- User bị vô hiệu hóa/mất hồ sơ hợp lệ, Student bị xóa/vô hiệu hóa hoặc Guardian mất liên kết sẽ được đối chiếu để thu hồi grant không còn hợp lệ. Đây là invalidation bảo mật, không phải đồng bộ Share theo lớp hay scheduled task.
- Khi đổi định danh một DocShare, yêu cầu thu hồi rồi tạo mới; không cho sửa đối tượng/người nhận tại chỗ để bỏ sót grant phụ thuộc.
- Lock resource và dùng native query-builder locking reads cho grant/thu hồi, tránh đọc snapshot cũ của MariaDB REPEATABLE READ ở các bước kiểm tra chính.
- Đường tải private, `get_content` và ZIP vẫn kiểm tra parent grant, file hiện tại và quyền đáp án. Link cũ không giữ quyền tải sau thay file.
- API mới thay đổi Share dùng POST. Adapter giới hạn cho endpoint Share gốc yêu cầu POST khi đối tượng thuộc tính năng này; đối tượng khác giữ hành vi Frappe.
- Không tạo job gửi thông báo hay tự động gửi Learning Plan.

## Hướng dẫn thao tác

### Cấp quyền tài liệu

1. Đăng nhập quản lý hoặc giáo viên sở hữu tài liệu.
2. Mở tài liệu tại `/desk/learning-resource`, hoàn tất Main Material và chuyển Published.
3. Bấm **Chia sẻ / Thu hồi quyền**.
4. Chọn học viên/phụ huynh trong danh sách, chọn **Cấp quyền Read**, bấm **Áp dụng**.
5. Nếu không thấy người nhận, kiểm tra tài khoản, Student/Guardian link, roster active và phân công Instructor của Student Group. Không mở quyền User toàn cục để xử lý.

### Cấp hoặc thu hồi đáp án

1. Tài khoản đó phải có quyền tài liệu chính trước.
2. Vào **Các file đính kèm**, mở bản ghi **Answer Key**.
3. Dùng **Chia sẻ / Thu hồi quyền** trên bản ghi file và chọn cùng tài khoản.
4. Thu hồi đáp án bằng cùng dialog; muốn thu hồi toàn bộ thì thao tác trên tài liệu chính.

### Kiểm tra với tài khoản người học

- Backend đã hỗ trợ browse thông thường qua `ling_ielts.api.resources.browse_resources`, liệt kê file qua `list_resource_files` và tải qua `get_resource_file`.
- Desk form chỉ dùng với tài khoản được quyền vào Desk. Phase 3 không biến Website User thành System User.
- Trang thư viện/semantic search dành cho portal chưa triển khai ở giai đoạn này. Không coi backend browse là đã hoàn thành UI thư viện người học.

## Files thay đổi

- Mới: `resources/sharing.py`, `public/js/resource_sharing.js`, `tests/test_resource_sharing.py`.
- Cập nhật: `resources/model.py`, `resources/file_model.py`, `resources/file_security.py`, `api/resources.py`, `hooks.py`.
- Cập nhật DocPerm JSON cho Learning Resource, hai subtype, file binding và các danh mục liên quan.
- Điều chỉnh test Phase 1: người học hiện có Read có điều kiện nên danh sách không có tài liệu trả về rỗng, thay vì lỗi thiếu quyền DocType.
- Không thêm dependency, bảng ACL, checkbox quyền, vector table hoặc provider AI.

## Triển khai và kiểm thử

- Đã backup trước migrate: `20261212_111921-school_localhost-database.sql.gz`, private/backups của site trong container.
- Migration chuẩn Frappe để đồng bộ DocPerm đã thành công.
- Test dùng `IntegrationTestCase`, native DocShare, các fixture lớp/học viên/quan hệ thật và File private thật. Fixture được rollback; không thay đổi dữ liệu mẫu đang sử dụng.
- Fixture lớp dùng hook `skip_ling_fee_check` sẵn có để tách prerequisite học phí khỏi kiểm thử ACL; không thay đổi quy tắc học phí trong production.
- Phạm vi kiểm thử: Share độc lập, parent/child, đáp án riêng, revoke cascade, Draft/Archived, không tự khôi phục, ngoài phạm vi, không tăng quyền, picker/API, mất quan hệ Guardian, đổi roster không tự revoke, Center-wide, Program Course fallback, vô hiệu hóa User, xóa Student và POST qua dispatcher.
- Kết quả: **17 test Phase 3 + 10 test Phase 1 + 19 test Phase 2 = 46 test đạt**. Logs nằm `/tmp/test_resource_sharing.log` và các log module Phase 1/2 trong container.
- Chưa nghiệm thu UI bằng browser, CSRF/login end-to-end, load/concurrency hoặc toàn bộ regression ngoài ba module resource. Không khẳng định các kiểm thử đó đã đạt.

Chưa commit/push. Phase 4 — Embedding Infrastructure chưa được bắt đầu; chờ duyệt giai đoạn tiếp theo.
