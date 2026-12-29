"""Isolated Locust load test suite for Assignment Team Registration Portal (target: up to 850+ concurrent users).

IMPORTANT: Never run against production Railway database. Point --host to an isolated staging/local server.

Usage:
  locust -f backend/tests/locustfile.py --host http://127.0.0.1:8001 --headless -u 850 -r 50 -t 30s
"""

from __future__ import annotations

import os
import random

from locust import HttpUser, between, task

ADMIN_USERNAME = os.getenv("LOADTEST_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("LOADTEST_ADMIN_PASSWORD", "Admin@Portal2026")
FACULTY_EMAIL = os.getenv("LOADTEST_FACULTY_EMAIL", "faculty1@rgmcet.edu.in")
FACULTY_PASSWORD = os.getenv("LOADTEST_FACULTY_PASSWORD", "rgm@123")
STUDENT_DOB = os.getenv("LOADTEST_STUDENT_DOB", "15/08/2006")
STUDENT_COUNT = int(os.getenv("LOADTEST_STUDENT_COUNT", "850"))


class StudentPortalUser(HttpUser):
    wait_time = between(0.5, 2.0)
    weight = 10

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
    def view_student_dashboard_and_team(self) -> None:
        self.client.get("/api/portal/status", name="/api/portal/status")
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get("/api/auth/me", headers=headers, name="/api/auth/me")
        self.client.get("/api/student/me", headers=headers, name="/api/student/me")
        self.client.get("/api/student/my-team", headers=headers, name="/api/student/my-team")

    @task(2)
    def view_faculty_guide_and_weekly_activities(self) -> None:
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get("/api/teams/faculty-guide", headers=headers, name="/api/teams/faculty-guide")
        self.client.get("/api/teams/weekly-activities", headers=headers, name="/api/teams/weekly-activities")

    @task(1)
    def check_health(self) -> None:
        self.client.get("/health", name="/health")


class FacultyPortalUser(HttpUser):
    wait_time = between(1.0, 3.0)
    weight = 2

    def on_start(self) -> None:
        self.token = None
        resp = self.client.post(
            "/api/faculty-portal/login",
            json={"username": FACULTY_EMAIL, "password": FACULTY_PASSWORD},
            name="/api/faculty-portal/login",
        )
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")

    @task(4)
    def poll_faculty_dashboard(self) -> None:
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get("/api/faculty-portal/dashboard", headers=headers, name="/api/faculty-portal/dashboard")

    @task(2)
    def view_weekly_activities_and_visits(self) -> None:
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get("/api/faculty-portal/weekly-activities", headers=headers, name="/api/faculty-portal/weekly-activities")
        self.client.get("/api/faculty-portal/visits", headers=headers, name="/api/faculty-portal/visits")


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

    @task(4)
    def poll_admin_stats_and_teams(self) -> None:
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get("/api/admin/stats", headers=headers, name="/api/admin/stats")
        self.client.get(
            "/api/admin/teams?page=1&page_size=25",
            headers=headers,
            name="/api/admin/teams",
        )

    @task(1)
    def poll_admin_monitoring_and_students(self) -> None:
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get("/api/admin/students?page=1&page_size=25", headers=headers, name="/api/admin/students")
        self.client.get("/api/admin/monitoring/overview", headers=headers, name="/api/admin/monitoring/overview")
