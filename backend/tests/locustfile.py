"""Isolated Locust load test suite for staging (target: 100, 250, 500, 1,000 concurrent users).

IMPORTANT: Never run against production Railway database. Point --host to an isolated staging server.

Usage:
  locust -f backend/tests/locustfile.py --host http://127.0.0.1:8000 --headless -u 1000 -r 50 -t 2m
"""

from __future__ import annotations

import os
import random

from locust import HttpUser, between, task

ADMIN_USERNAME = os.getenv("LOADTEST_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("LOADTEST_ADMIN_PASSWORD", "Admin@Portal2026")
STUDENT_DOB = os.getenv("LOADTEST_STUDENT_DOB", "15/08/2006")
STUDENT_COUNT = int(os.getenv("LOADTEST_STUDENT_COUNT", "1000"))


class StudentPortalUser(HttpUser):
    wait_time = between(0.5, 2.0)

    def on_start(self) -> None:
        idx = random.randint(1, max(1, STUDENT_COUNT))
        self.reg_no = f"24091A{idx:04d}"
        self.token = None
        resp = self.client.post(
            "/api/auth/student/login",
            json={"registration_number": self.reg_no, "password": STUDENT_DOB},
            name="/api/auth/student/login",
        )
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")

    @task(5)
    def check_portal_and_team_status(self) -> None:
        self.client.get("/api/portal/status", name="/api/portal/status")
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get("/api/student/me", headers=headers, name="/api/student/me")
        self.client.get("/api/student/my-team", headers=headers, name="/api/student/my-team")

    @task(1)
    def check_health(self) -> None:
        self.client.get("/health", name="/health")


class AdminDashboardUser(HttpUser):
    wait_time = between(2.0, 5.0)
    weight = 1

    def on_start(self) -> None:
        self.token = None
        resp = self.client.post(
            "/api/auth/admin/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
            name="/api/auth/admin/login",
        )
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")

    @task
    def poll_admin_stats(self) -> None:
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get("/api/admin/stats", headers=headers, name="/api/admin/stats")
        self.client.get(
            "/api/admin/teams?page=1&page_size=25",
            headers=headers,
            name="/api/admin/teams",
        )
