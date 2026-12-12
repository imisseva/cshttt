# Learning Resources & Learning Plan — Phase 4–8

## Trạng thái bàn giao

Đã triển khai mã cho Phase 4–8 trong app `ling_ielts`, migrate trên site hiện có và kiểm thử tích hợp. **Chưa nghiệm thu Gemini/DeepSeek thật hoặc chất lượng semantic**, vì cả hai provider hiện chưa bật và chưa có API key trên site.

| Phase | Đã triển khai | Phần còn cần xác nhận vận hành |
|---|---|---|
| 4 — Embedding | Gemini REST, metadata hash, jobs after commit, retry, status, stale protection, native vector table/index, deletion | Provider thật, quota và worker gọi Gemini thật |
| 5 — Search | Structured filters, semantic distance, permission-first candidates, structured degraded mode, limits, thư viện web | Relevance trên corpus thật; chưa chốt threshold |
| 6 — AI tools | Ba tool cụ thể trong Single Agent hiện có, JSON schema, reauthorization, giữ numeric guard | Chat/provider end-to-end với DeepSeek thật |
| 7 — Learning Plan | DocTypes, ownership, manual CRUD, resource associations, proposal/review/save, UI riêng | Nội dung đề xuất thực tế cần học viên/giáo viên xem lại |
| 8 — Integration | DB/File thật; provider mock ghi rõ; regression, index probe, browser smoke | Load/concurrency, nhiều thiết bị và provider quality chưa đo |

Không thêm backend/framework/vector DB khác, Google SDK, S3/MinIO, OCR/file parsing, Question Bank, chấm điểm hoặc gửi Learning Plan tự động.

## Mở giao diện

- Thư viện: `/learning-resources`.
- Kế hoạch: `/learning-plans`.
- Portal hiện có đã thêm hai liên kết tương ứng.
- Desk Learning Resource có nút mở thư viện và nút tạo lại embedding cho quản lý.
- Settings: `/desk/learning-resource-settings`, có thống kê Pending/Completed/Failed.

Các trang dùng Frappe session và CSRF. Parent/teacher/manager chỉ xem kế hoạch trong phạm vi; chỉ tài khoản liên kết đúng một Student đang hoạt động mới có chức năng tạo kế hoạch cá nhân. Website User không bị đổi thành System User.

## Phase 4 — Thiết kế vector thực tế

MariaDB đang chạy: **11.8.9**, Frappe **16.55.2**.

```text
Learning Resource (source of truth)
   name ─── UNIQUE resource_id
                 ling_ielts_resource_vector
                 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY
                 resource_id VARCHAR(140) UNIQUE
                 resource_type VARCHAR(140)
                 embedding VECTOR(768) NOT NULL
                 model / dimension / content_hash / metadata_schema_version
                 is_active / created_at / modified_at
                 VECTOR INDEX resource_embedding DISTANCE=cosine
```

MariaDB từ chối PK `VARCHAR(140)` utf8mb4 với lỗi giới hạn khóa chính vector index 256 byte. Dùng surrogate BIGINT, vẫn giữ `resource_id` UNIQUE để bảo đảm một vector hiện tại cho mỗi resource. Không đổi kiến trúc nghiệp vụ.

- Mặc định ban đầu: `gemini-embedding-001`, 768 chiều, `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY`.
- Native index dùng cosine; giữ M mặc định của MariaDB, không tự tune cho quy mô lớn.
- Model/dimension được bảo vệ ở server; thay đổi cần migration và re-embed, không chỉ đổi Settings.
- Chỉ `resources/vector_repository.py` viết SQL vector. Business CRUD dùng ORM.
- Dữ liệu embedding: title, description, skill labels, Program labels, material/assessment subtype, kind. Không đọc tên/nội dung file, đáp án hoặc filesystem.
- Metadata thay đổi: hash mới, Pending, vector cũ inactive; enqueue sau commit khi đã Published và cấu hình hợp lệ.
- Worker không ghi/khóa resource trong lúc gọi HTTP; sau response khóa và so lại hash/status. Job cũ không ghi đè metadata mới. Job cho resource đã xóa kết thúc an toàn.
- Duplicate completed job bỏ qua; retry chủ động cho phép regenerate. Lỗi provider lưu mã lỗi sạch, không in key hoặc response nhạy cảm.
- Trạng thái sử dụng: Pending/Completed/Failed; không tuyên bố có màn hình tiến độ Processing.
- Archive/Draft loại vector khỏi retrieval; xóa resource xóa vector và các phụ thuộc qua native lifecycle. Nếu Plan Resource Item còn tham chiếu thì chặn hard delete và đề nghị Archive.

## Cấu hình Gemini

1. Quản lý mở Learning Resource Settings.
2. Nhập key vào trường Password **Gemini API key**, bật **Bật Gemini embedding**, lưu. Key dùng mã hóa Password chuẩn Frappe; không đưa lên Git/frontend.
3. Đảm bảo Redis queue và bench worker chạy.
4. Tạo tài liệu, file Main Material và Publish; hoặc dùng **Tạo lại embedding** cho resource Pending/Failed đã có.
5. Theo dõi trạng thái trên resource và nút **Thống kê embedding** ở Settings.

Giới hạn external embedding: 10 yêu cầu/phút theo tài khoản/context, qua Redis sẵn có. Những job vượt giới hạn ghi Failed để quản lý retry sau. Không xây scheduler tự gửi hoặc hệ provider fallback. Tìm kiếm cấu trúc và tạo tài liệu vẫn sử dụng được khi chưa cấu hình Gemini.

## Phase 5 — Search

- Tất cả candidate đi qua native `get_list`, document permission và `resource_readable` trước SQL vector; recheck trước trả kết quả.
- Filters: name/title/resource_type, creation dates, skill, level, material_type, assessment_type, course, class, status.
- Link filters kiểm tra record và quyền đọc. Explicit filters thắng inferred filters; không tự nới điều kiện.
- Default 10; Settings chỉnh mặc định/tối đa (server bound tối đa 200).
- Cosine distance là khoảng cách, không phải xác suất đúng. Không đặt similarity threshold khi chưa đánh giá corpus.
- Khi có query và chọn semantic: query embedding → rank vector được phép. Resource chưa có vector được xếp sau, kèm cảnh báo. Khi Gemini không khả dụng, trả structured/keyword mode có thông báo, không âm thầm gọi provider khác.
- Structured search không gọi Gemini. Không có tài liệu được phép thì cũng không gọi Gemini.
- UI hiển thị metadata nhập tay và file người dùng được phép xem. Answer Key tiếp tục cần Share riêng.

Protocol đánh giá: `search_evaluation.json`. Đây là tập câu hỏi/tiêu chí dự kiến, **không phải số liệu chất lượng đã đo**.

### Probe DB đã chạy

Fixture 100 vector one-hot tổng hợp, rollback sau test. Một lượt đo insert + rank + EXPLAIN là **0,2035 giây**; không phải latency riêng của truy vấn, benchmark tải hay số liệu production.

`EXPLAIN` truy vấn nearest-neighbor không có ACL filter cho thấy `key=resource_embedding`, `type=index`, estimated rows 10. Query rank có tập ID được phép có thể được optimizer chọn đường thực thi khác; không ép dùng ANN khi tập nhỏ.

Đã kiểm tra insert/upsert, cosine same-vector=0, dimension/finite/zero validation, delete + rollback khôi phục vector. Không suy ra semantic relevance từ vector tổng hợp.

## Phase 6 — Single Agent

Đăng ký ba tool cụ thể:

- `search_learning_resources`: query + filters có schema cố định, không nhận SQL hoặc tên DocType tùy ý.
- `get_learning_resource`: metadata và nhãn file đã lọc quyền, không đọc nội dung file.
- `propose_personal_learning_plan`: chỉ cho Student, identity lấy từ session, tạo proposal cần review; không có tool save/delete Plan cho LLM.

Giữ pipeline/session memory và kiểm tra nguồn/quyền của agent hiện có. Giữ nguyên numeric claim guard của câu trả lời dữ liệu. Tool timeout cho search/proposal được điều chỉnh theo timeout HTTP, vẫn bị chặn bởi deadline của turn.

## Phase 7 — Plans

```mermaid
erDiagram
    Student ||--o{ "Learning Plan" : owns
    Program ||--o{ "Learning Plan" : current_or_target_level
    "Learning Plan" ||--o{ "Learning Plan Item" : standalone_steps
    "Learning Plan Item" ||--o{ "Plan Resource Item" : child_references
    "Learning Resource" ||--o{ "Plan Resource Item" : referenced
```

- Plan: Student, title, description, current/target Program, dates, status, creation source/model, unique proposal token.
- Item: standalone linked Plan, sequence, objective, resources, planned date, status, notes.
- Native standard fields supply ownership and creation time. No duplicate Student/Level or custom business SQL table.
- Student identity is resolved in backend; payload không được nhận Student ID/owner/provenance tùy ý. Một tài khoản phải có đúng một Student active qua User Link.
- Parent read theo quan hệ con; teacher read theo lớp được phân công; manager read theo quyền hiện có. Không cấp DocShare cho Plan để tránh native fallback vượt ownership.
- Student quản lý kế hoạch mình sở hữu; item khóa parent để kiểm tra thứ tự/identity/date và scope.
- Active cần có item; Completed cần ít nhất một item và mọi item Completed. Hoàn thành là do học viên đánh dấu, không phải điểm số/chứng nhận đã xác minh.
- Không có chuyển trạng thái tự động hoặc thông báo định kỳ.
- References chỉ nhận resource Published người lưu được phép đọc. Plan đã lưu không giữ quyền tài liệu nếu Share bị thu hồi. API/UI xem Plan ẩn reference không còn được phép; không cung cấp file URL từ lịch sử Plan.
- Chỉ giới hạn abuse ở payload: tối đa 50 bước, 20 references/bước. Không coi đó là giới hạn nghiệp vụ lâu dài của khóa học.

### Flow AI

1. Xác minh Student từ session, kiểm tra DeepSeek enabled/key.
2. Lấy learning metrics được phép bằng logic hiện có, không tự bịa dữ liệu thiếu.
3. Tìm tối đa 10 resource được phép, giới hạn độ dài metadata đưa vào prompt.
4. DeepSeek trả JSON proposal; backend kiểm tra ngày, schema, trạng thái chưa hoàn thành, Program và resource references trong candidate set.
5. Proposal giữ tạm 30 phút trong Redis, gắn đúng tài khoản; chưa có Plan trong DB.
6. Học viên xem lại mục tiêu, bước và tài liệu. Có thể lưu nguyên đề xuất hoặc chuyển sang chỉnh sửa thủ công.
7. Khi xác nhận, reauthorize resource/student rồi insert Plan/items qua ORM. Unique proposal token giúp không tạo hai Plan cho cùng đề xuất.

Đề xuất là hoạt động tương lai, không thay thế kết quả học tập hay nhận xét giáo viên. Không khẳng định tự động chứng minh được tính đúng của mọi câu văn AI; người học phải review.

### Cấu hình DeepSeek

Dùng **Ling AI Settings** và cơ chế key/model hiện có, không tạo cấu hình provider thứ hai. Khi chưa cấu hình, UI báo rõ AI chưa khả dụng; manual Plan hoạt động độc lập.

## Phase 8 — Kiểm thử và bằng chứng

Lệnh chạy từng module qua native Frappe runner:

```powershell
docker exec -w /workspace/development/frappe-bench devcontainer-example-frappe-1 bench --site school.localhost run-tests --module ling_ielts.tests.test_learning_features --skip-before-tests
```

`allow_tests` được bật tạm trong script kiểm thử và luôn khôi phục trong finally; fixture DB/File rollback. Không giữ tài khoản/resource/vector mẫu trên site sau test.

Kết quả đã chạy:

| Module | Test đạt |
|---|---:|
| test_learning_features | 37 (gồm 17 sharing regression kế thừa) |
| test_resources | 10 |
| test_resource_files | 19 |
| test_ai_backend | 30 |
| Tổng số case thực thi | 96 |

Bao gồm ACL theo lớp/guardian, answer key, revoke/archive, physical file protection, vector SQL thật, stale/duplicate jobs, simulated API failure, search ACL/filters/degraded mode, manual Plan CRUD, cross-student denial, AI proposal user binding/review/idempotence, unknown reference rejection, deletion integrity và AI chat regression.

Transport Gemini và DeepSeek trong test là mock, ghi rõ trong source. Không có live provider call hoặc số liệu precision/recall. Browser smoke đã mở thư viện, kế hoạch và form; chưa thay thế UAT đầy đủ mọi role/thiết bị/CSRF/login/concurrency.

## Backup, migration và vận hành

- Backup đầy đủ trước migration: `20261212_114325-school_localhost-database.sql.gz`, `...-files.tar`, `...-private-files.tar` trong private/backups của site.
- Migration patch: `ling_ielts.patches.resource_vectors`, sau model sync. Không manually sửa schema production ngoài migration.
- Khi chuyển máy/triển khai: mang code app, chạy bench migrate; cấu hình key riêng tại site; khôi phục cả DB và public/private files nếu cần phục hồi dữ liệu.
- Vector là dữ liệu phụ có thể tái tạo; không dùng vector table làm quyền truy cập hoặc nguồn sự thật nghiệp vụ.
- Không commit backup, site_config, API key hoặc dependency/build assets không cần thiết.
- Code hiện chưa commit/push theo yêu cầu thực thi phase; không tự publish lên GitHub.

## File chính mới/cập nhật

- `resources/vector_repository.py`, `embedding.py`, `search.py`, `operations.py`, `deletion.py`.
- `learning_plans/service.py`, `proposals.py`, `api/learning_plans.py`, phần mở rộng `api/resources.py`.
- `ai/resource_tools.py`, registry trong `ai/tools.py`, prompt và timeout trong `ai/agent.py`.
- DocType Learning Plan / Learning Plan Item / Plan Resource Item; bổ sung metadata Resource/Settings.
- `www/learning-resources.html`, `learning_resources.py`, `learning-plans.html`, `learning_plans.py`; `public/js/learning_hub.js`, `public/css/learning_hub.css` và liên kết Portal.
- `patches/resource_vectors.py`, `patches.txt`, `hooks.py`, tests và hướng dẫn này.

Tham khảo kỹ thuật đối chiếu: [MariaDB CREATE TABLE with Vectors](https://mariadb.com/docs/server/reference/sql-structure/vectors/create-table-with-vectors), [Gemini embeddings](https://ai.google.dev/gemini-api/docs/embeddings). Hành vi thực tế lấy từ runtime/test đã cài, không suy đoán chỉ từ docs.
