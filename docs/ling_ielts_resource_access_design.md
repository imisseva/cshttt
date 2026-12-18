# Ling IELTS — Thiết kế phân quyền tài liệu & tuân thủ convention Frappe

Tài liệu này chốt mô hình phân quyền tài liệu học tập trong app `ling_ielts`, các extension point
được dùng, các điểm **cố ý khác Frappe mặc định** (policy) và những hạn chế đã biết.

## 1. Mô hình 2 lớp

| Lớp | Nguồn | Lưu ở đâu | Ai tạo |
|---|---|---|---|
| **Grant tay** | Chia sẻ từng tài khoản (read-only) | `DocShare` (native) | Quản lý / chủ sở hữu / GV phân công lớp (đáp án) |
| **Quyền suy ra** | Thành viên lớp (`Learning Resource.classes`), Center-wide, GV phân công lớp | Không lưu — tính từ roster mỗi lần kiểm tra | Tự động |

- Không có bảng quyền song song. `DocShare` vẫn là nơi duy nhất lưu grant tay.
- Rời lớp / đổi phân công → mất quyền suy ra ngay, không cần dọn dữ liệu.
- Grant tay là độc lập: không bị thu hồi khi rời lớp; chỉ bị thu hồi khi tài liệu Unpublish,
  guardian bị gỡ, tài khoản bị disable, hoặc quản lý thu hồi.

## 2. Ma trận quyền đọc tài liệu

| Tài liệu | Học viên / phụ huynh trong lớp | Học viên / phụ huynh ngoài lớp | GV phân công lớp | GV không phân công | Quản lý |
|---|---|---|---|---|---|
| Course-specific | ✅ đọc | ❌ (trừ khi được share tay) | ✅ đọc | ❌ | ✅ |
| Center-wide (Published) | ✅ | ✅ | ✅ | ✅ | ✅ |

### Answer Key (file có `Learning Resource File Role.is_answer_key = 1`)

| Trường hợp | Học viên / phụ huynh | Giáo viên | Quản lý / chủ sở hữu |
|---|---|---|---|
| Center-wide | ✅ tự xem | ✅ tự xem | ✅ |
| Course-specific, trong lớp | ❌ cần cấp riêng | ✅ tự xem (phân công lớp) | ✅ |
| Course-specific, ngoài lớp | ❌ | ❌ | ✅ |

- Cấp đáp án Course-specific **chỉ trong phạm vi lớp** (học viên/phụ huynh của lớp, GV phân công).
- GV phân công lớp được **cấp/thu hồi** đáp án (không được share tài liệu chính, không sửa/thay file).
- Không ai được share cho chính mình; không dùng `Everyone`; share chỉ cấp `read`.

## 3. Extension point sử dụng (đều là hook chính thức)

| Hook | Dùng cho |
|---|---|
| `has_permission["Learning Resource"/"Learning Material"/"Assessment Resource"]` | Chỉ **chặn** khi không đủ điều kiện (đúng contract: controller chỉ được deny) |
| `permission_query_conditions[...]` | Lọc danh sách theo lớp / Center-wide / DocShare |
| `has_permission["Learning Resource File"]` + `permission_query_conditions` | Ẩn & chặn bản ghi file đáp án |
| `has_permission["File"]` + `extend_doctype_class["File"]` | Áp quyền tải cho blob private (`is_downloadable`, `get_content`, `on_trash`) |
| `doc_events["DocShare"]["validate"]` | Kiểm tra POST, cấm `Everyone`, cấm cấp write/submit/share, kiểm tra phạm vi người nhận |
| `doc_events["DocShare"]["on_trash"]` | Cascade thu hồi share file khi thu hồi share tài liệu |
| `doc_events["User"/"Student"/"Guardian"]["on_update"/"after_delete"]` | Thu hồi share khi mất tư cách |
| `override_whitelisted_methods` | `upload_file`, `zip_files` (cần chặn trước khi ghi blob) |

**Không** patch core, không sửa file trong `apps/frappe`.

## 4. Điểm cố ý khác mặc định Frappe (policy — không phải lỗi)

| Điểm khác | Lý do |
|---|---|
| Cấm share `Everyone` | Mọi grant phải truy vết theo từng tài khoản |
| Share chỉ `read` | Quyền ghi do Role + chủ sở hữu quyết định |
| Chặn upload trực tiếp vào `Learning Resource`, `Learning Material`, `Assessment Resource` | Buộc đi qua `Learning Resource File` để áp role & quyền tải |
| Tự thu hồi share khi Unpublish / mất guardian / disable user | Tránh quyền "treo" ngoài vòng đời tài liệu |
| Bắt buộc POST cho thao tác share trên 4 doctype bảo vệ | Chống CSRF; kiểm tra đặt trong `DocShare` validate/on_trash (không override API core) |

## 5. Hạn chế đã biết

1. **UI native "Shared with"/avatar chỉ đọc `DocShare`** → không thấy quyền suy ra (theo lớp /
   Center-wide / GV phân công) và không thấy share đáp án (nằm trên bản ghi file). Đây là giới hạn
   của Frappe, không phải lỗi app. Cần xem quyền thực tế thì dùng picker "Chia sẻ đáp án" /
   "Chia sẻ / Thu hồi quyền" hoặc kiểm tra `DocShare` + roster.
2. **`condition_for` chạy nhiều truy vấn con** mỗi lần kiểm tra quyền. Với dữ liệu lớn nên bổ sung
   cache theo request (chưa làm — không thuộc phạm vi chuẩn hoá convention).
3. **`File` là doctype hạ tầng dùng chung**; mọi đường tải đều đi qua `is_downloadable()` /
   `get_content()` / `has_permission("File")`. Khi thêm chức năng file mới phải kiểm tra lại đường tải.

## 6. Checklist khi sửa code phân quyền

- [ ] Chỉ dùng hook trong `hooks.py`, không sửa core.
- [ ] `has_permission` chỉ **deny**; grant dựa trên DocPerm/DocShare.
- [ ] Mọi thay đổi quyền phải thu hồi được (revoke) và có test.
- [ ] Không tạo `DocShare` tự động theo roster.
- [ ] Test: `bench run-tests --module ling_ielts.tests.test_resource_sharing` và
      `--module ling_ielts.tests.test_learning_features`.