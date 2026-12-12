# Learning Resources — Phase 2: File Management

## Kết quả

- `Learning Resource File`: bản ghi độc lập liên kết tài liệu, vai trò và File hiện tại; không có `student_access` hay ACL tự tạo.
- `Learning Resource File Role`: danh mục mở rộng được; seed Main Material, Supporting Material, Audio, Transcript, Answer Key, Scoring Rubric, Explanation, Other.
- `Learning Resource Settings`: cấu hình do System Manager/Education Manager quản lý.
- Uploader gốc Frappe trên form, hỗ trợ nhiều bản ghi file và thay file hiện tại; không xây hệ thống lưu trữ khác.
- Published yêu cầu đúng bản ghi chuyên biệt, ít nhất một Main Material, mọi bản ghi đính kèm có File private hợp lệ trên ổ đĩa. Cho phép nhiều Main Material.
- Không cho xóa Main Material cuối hoặc đổi vai trò làm mất Main Material khi tài liệu đang Published; không xóa bản ghi chuyên biệt khi Published.

## Giới hạn upload đã được duyệt

| Cấu hình | Mặc định |
|---|---|
| Dung lượng/file | 25 MB; giới hạn global Frappe thấp hơn vẫn có hiệu lực |
| Số bản ghi file/tài liệu | 20, tính cả bản ghi đang chờ upload |
| Định dạng | PDF, DOCX, XLSX, MP3, WAV, MP4, PNG, JPG/JPEG, WebP |
| Không nhận | ZIP tổng quát, executable/script, HTML/SVG, định dạng macro |

Kiểm tra extension, MIME cho phép, signature và tên entry của container Office để chặn macro; không giải nén, đọc nội dung học tập, OCR hay tạo mô tả AI. Đây không phải hệ thống quét malware. Thêm định dạng ngoài nhóm được kiểm tra cần mở rộng validation, không chỉ sửa cấu hình.

## Quyền và bảo vệ đường tải

- Role/ownership hiện có tiếp tục quản lý tài liệu; file thuộc tài liệu của giáo viên được quản lý trong cùng phạm vi.
- Giữ Share/DocShare gốc. Chặn Share trực tiếp `File`; quyền file độc lập dùng `Learning Resource File` trong giai đoạn chia sẻ tiếp theo.
- **Phase 2 vẫn staff-only**: Share cho học viên/phụ huynh và chính sách cấp quyền đáp án cụ thể được mở ở Phase 3. Không tuyên bố đã hoàn thành chia sẻ cho người học.
- Extension `File` qua `extend_doctype_class` v16, không sửa core hoặc monkey-patch.
- Kiểm tra file hiện tại trước `is_downloadable` và `get_content`; File owner/Share không bỏ qua được kiểm tra này.
- Override có giới hạn cho upload/ZIP và alias legacy. File không thuộc chức năng mới tiếp tục dùng hành vi gốc.
- Upload wrapper kiểm tra private trước khi handler gốc ghi multipart/chunk tạm xuống ổ đĩa; không chỉ kiểm tra sau upload.
- Chặn chuyển file tài liệu sang public, di chuyển attachment, gắn URL/copy File Library hoặc sửa Link File bằng REST/form để vượt validation.
- Không hỗ trợ attach trực tiếp lên Learning Resource/Learning Material/Assessment Resource; phải qua bản ghi File có vai trò.

## File trùng nội dung và thay thế

Frappe deduplicate theo hash và có thể dùng chung URL. Native lookup cho tải file chấp nhận bất kỳ File alias nào có quyền đọc. Vì vậy:

- Từ chối alias/hash trùng liên quan tới file tài liệu, kể cả copy sang public hoặc tài liệu khác. Thông báo giải thích xung đột quyền; không âm thầm dùng chung blob.
- Upload lại đúng nội dung của chính file hiện tại là idempotent.
- Khóa ORM trên resource bảo vệ publication/count/replacement; khóa metadata chung và locking query builder bảo vệ kiểm tra alias. Không viết raw SQL cho business CRUD.
- Giới hạn khóa chung phù hợp quy mô ban đầu; chưa benchmark tải đồng thời hoặc tối ưu throughput. Có thể phải chờ lock khi upload đồng thời.
- File cũ lập tức mất quyền tải khi Link hiện tại thay đổi; xếp cleanup sau commit. Job cleanup kiểm tra lại tham chiếu và dùng native `delete_doc(File)`.
- Native deletion giữ blob còn File khác tham chiếu. Không dùng `os.remove` riêng. Xóa bản ghi đính kèm sử dụng lifecycle remove_all/after_commit gốc của Frappe.
- Không xây user-facing version history. Hoạt động đính kèm/comment chuẩn của Frappe vẫn tồn tại; đường tải file cũ bị chặn.

## Dùng thử

1. Mở `/desk/learning-resource`, tạo tài liệu Draft và điền phân loại/phạm vi.
2. Tạo Learning Material hoặc Assessment Resource liên kết đúng tài liệu.
3. Trên tài liệu, bấm **Thêm file tài liệu**.
4. Chọn **Vai trò file = Main Material**, lưu bản ghi.
5. Bấm **Tải lên / Thay file**, chọn file được phép. Upload hoàn tất form sẽ tải lại.
6. Thêm các bản ghi Audio/Transcript/Answer Key nếu cần, mỗi bản ghi có file hiện tại riêng.
7. Trở lại tài liệu, chuyển **Published** rồi lưu.
8. Xem **Các file đính kèm**; trên bản ghi file bấm **Tải file hiện tại**.
9. Thay file bằng cùng nút upload. Muốn thêm một attachment mới cho tài liệu Published, chuyển Draft trước, hoàn tất file rồi xuất bản lại.
10. Chỉnh giới hạn tại `/desk/learning-resource-settings` bằng tài khoản quản lý.

Không dùng Share trực tiếp trên File gốc. Quyền learner/guardian là Phase 3, không cấp bằng cách bỏ qua guard hiện tại.

## Migration, kiểm thử và giới hạn xác nhận

- Backup trước migration: `20261212_105503-school_localhost-database.sql.gz`, nằm trong private/backups của site trong container.
- Migration chuẩn và patch `ling_ielts.patches.resource_file_catalogs` đã thành công trên Frappe 16.55.2 / MariaDB 11.8.9.
- 10 test model Phase 1 chạy lại thành công.
- **19 integration test Phase 2: OK**, dùng `IntegrationTestCase`, DB thật và File filesystem thật; rollback fixture và native cleanup sau kiểm thử.
- Bao gồm upload multipart qua dispatcher, private download, ZIP, giáo viên tự upload/thay file, cross-owner denial, public mutation, alias/dedup, file cũ, xóa attachment, Main Material, giới hạn, macro, file thường không bị thay đổi hành vi.
- Dispatcher test không thay thế kiểm thử đăng nhập/CSRF trên HTTP hay kiểm thử giao diện bằng trình duyệt. Chưa nghiệm thu UI trực quan, tất cả định dạng trên thiết bị thực, load/concurrency hoặc background worker end-to-end. Job cleanup được gọi trực tiếp trong integration test để kiểm tra logic; chưa nghiệm thu vận hành queue cleanup thực tế.
- Không thêm dependency, Gemini/vector/AI/Plan hoặc scheduled delivery.
- Chưa commit/push; chưa bắt đầu Phase 3.

## File chính

- `ling_ielts/resources/file_model.py`, `file_policy.py`, `file_security.py`.
- `ling_ielts/api/resources.py`.
- DocType JSON/controller/JS trong `ling_ielts/ling_ielts/doctype/learning_resource_file*`, `learning_resource_settings` và form `learning_resource.js`.
- `ling_ielts/resources/model.py`, `hooks.py`, `patches.txt`, `patches/resource_file_catalogs.py`.
- `ling_ielts/tests/test_resource_files.py`.

Đường dẫn trên tương đối với app `frappe_docker/development/frappe-bench/apps/ling_ielts`.
