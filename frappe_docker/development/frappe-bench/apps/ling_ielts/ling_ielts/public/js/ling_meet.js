// Both forms read the saved schedule. Only the server creates Calendar events.
window.lingMeetPreview = function (frm, box, schedule) {
    const doc = frm.doc;
    const direct = doc.doctype === "Course Schedule";
    const active = () => frm.doc === doc && box[0].isConnected && window.cur_frm === frm;
    const bar = $("<div class='d-flex flex-wrap align-items-center mt-2 rounded'>")
        .css({ gap: "var(--margin-xs, 8px)", padding: "var(--padding-sm, 10px)",
            background: "var(--subtle-fg)", border: "1px solid var(--border-color)" })
        .appendTo(box);
    if (!direct) $("<strong>").text("Google Meet").appendTo(bar);
    const note = $("<div class='text-muted small d-flex flex-wrap align-items-center'>")
        .css({ gap: "var(--margin-xs, 8px)", minWidth: 0 }).appendTo(bar);
    if (!schedule) {
        note.text(direct ? __("Liên kết sẽ hiện sau khi lưu và đồng bộ buổi học.")
            : __("Liên kết sẽ hiện sau khi duyệt đơn và đồng bộ buổi dạy bù."));
        return;
    }

    function display(value) {
        let url;
        try {
            url = new URL(value);
        } catch {
            return false;
        }
        if (url.origin !== "https://meet.google.com" || url.username || url.password) return false;
        note.empty();
        $("<a>", { href: url.href, target: "_blank", rel: "noopener noreferrer", title: url.href })
            .addClass("btn btn-xs btn-primary").text(__("Vào phòng Meet")).appendTo(note);
        $("<button type='button' class='btn btn-xs btn-default'>")
            .text(__("Sao chép link")).on("click", () => frappe.utils.copy_to_clipboard(url.href))
            .appendTo(note);
        if (!direct) $("<span class='text-truncate'>").css("max-width", "100%")
            .text(url.pathname.slice(1)).attr("title", url.href).appendTo(note);
        return true;
    }

    async function check(remaining) {
        note.text(__("Đang kiểm tra liên kết Google Meet…"));
        try {
            const result = await frappe.db.get_value("Course Schedule", schedule, "custom_online_meeting_link");
            if (!active() || display(result.message?.custom_online_meeting_link)) return;
            if (remaining > 0) {
                setTimeout(() => { if (active()) check(remaining - 1); }, 3000);
                return;
            }
            note.text(__("Chưa có liên kết Google Meet. "));
        } catch {
            if (!active()) return;
            note.text(__("Không đọc được liên kết Google Meet. "));
        }
        $("<button type='button' class='btn btn-xs btn-default'>").text(__("Kiểm tra lại"))
            .on("click", () => check(0)).appendTo(note);
    }
    if (!direct || !display(doc.custom_online_meeting_link)) check(10);
};
