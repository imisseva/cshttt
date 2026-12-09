"""Optional local DEMO HTTP smoke. Reads credentials privately; prints no passwords/data.

Run from bench/sites with the bench Python. No ERP records are changed.
"""
import json
from pathlib import Path

import frappe
import requests

from ling_ielts.ai.security import check_record


def run():
    base = "http://127.0.0.1:8000"
    headers = {"Host": "school.localhost"}
    route = "/api/method/ling_ielts.api.dashboard.get_overview"
    guest = requests.get(base + route, headers=headers, timeout=20)
    assert guest.status_code in (401, 403), "Guest dashboard endpoint was not protected"
    credentials = json.loads(Path("school.localhost/private/code_backups/demo_access.json").read_text())
    users = ["demo.quanly@ling-ielts.test", "demo.giaoviena@ling-ielts.test",
             "demo.giaovienb@ling-ielts.test", "demo.hocviena@ling-ielts.test"]
    for user in users:
        entry = next(row for row in credentials if row["user"] == user)
        with requests.Session() as client:
            login = client.post(base + "/api/method/login", headers=headers,
                                data={"usr": user, "pwd": entry["password"]}, timeout=20)
            assert login.status_code == 200, "DEMO sign-in failed"
            response = client.get(base + route, headers=headers, params={"date": "2026-12-09"}, timeout=30)
            assert response.status_code == 200, "Dashboard request failed"
            payload = response.json()["message"]
            frappe.set_user(user)
            for row in payload["schedule"]["rows"]:
                check_record("Course Schedule", row["name"])
                assert "custom_online_meeting_link" not in row
            for row in payload["pending"]:
                check_record(row["doctype"], row["name"])
            for group in payload["navigation"]:
                for item in group["items"]:
                    assert frappe.has_permission(item["doctype"], "read")
        frappe.db.rollback()
    print("PASS HTTP: Guest denied; manager, two instructors and student authenticated; all returned records and navigation respect current permissions.")


if __name__ == "__main__":
    frappe.init(site="school.localhost")
    frappe.connect()
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
