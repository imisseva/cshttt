"""Read-only HTTP checks plus an incomplete, forbidden User-create request."""
import json
from pathlib import Path
from urllib.parse import quote

import requests


def run():
    base = "http://127.0.0.1:8000"
    headers = {"Host": "school.localhost"}
    credentials = json.loads(Path("school.localhost/private/code_backups/demo_access.json").read_text())
    expected = {"demo.quanly@ling-ielts.test": "manager", "demo.giaoviena@ling-ielts.test": "teacher",
                "demo.giaovienb@ling-ielts.test": "teacher", "demo.hocviena@ling-ielts.test": "student"}
    for entry in credentials:
        user = entry["user"]
        if user not in expected:
            continue
        with requests.Session() as client:
            assert client.post(base + "/api/method/login", headers=headers,
                data={"usr": user, "pwd": entry["password"]}, timeout=20).status_code == 200
            result = client.get(base + "/api/method/ling_ielts.api.dashboard.get_overview", headers=headers,
                                params={"date": "2026-12-09"}, timeout=30)
            assert result.status_code == 200, "Overview failed"
            data = result.json()["message"]
            assert data["access"]["persona"] == expected[user]
            menus = {item["doctype"] for group in data["navigation"] for item in group["items"]}
            if expected[user] != "manager":
                assert "User" not in menus and "Role Profile" not in menus
                listed = client.get(base + "/api/resource/User", headers=headers, params={"fields": '["name"]'}, timeout=20)
                assert listed.status_code == 200
                assert [row["name"] for row in listed.json()["data"]] == [user], "Cross-account User list leak"
                target = quote("demo.quanly@ling-ielts.test", safe="")
                assert client.get(base + "/api/resource/User/" + target, headers=headers, timeout=20).status_code == 403
                # Missing email guarantees no user can be created even if the permission check regresses.
                assert client.post(base + "/api/resource/User", headers=headers, json={"doctype": "User"}, timeout=20).status_code == 403
            if expected[user] == "teacher":
                assert not menus.intersection({"Fees", "Fee Structure", "Payment Entry"})
            if expected[user] == "student":
                assert "Student Attendance Tool" not in menus
            client.post(base + "/api/method/logout", headers=headers, timeout=20)
    print("PASS HTTP: four DEMO logins; role-specific dashboards/menus; direct User list/document/create boundaries enforced.")


if __name__ == "__main__":
    run()
