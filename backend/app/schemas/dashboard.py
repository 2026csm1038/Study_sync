"""Pydantic models for the Admin Dashboard (Page 5).

    ActivityOut   one line of the Recent Activity list
    DashboardOut  everything the dashboard shows, in one response
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ActivityKind = Literal["uploaded", "requested", "course_added", "approved", "rejected", "removed"]
# Which tab of Recent Activity a line belongs to.
ActivityAudience = Literal["admin", "student"]


class ActivityOut(BaseModel):
    id: str
    kind: ActivityKind
    audience: ActivityAudience = "student"
    text: str
    actor: str | None = None  # who did it
    at: datetime


class DashboardOut(BaseModel):
    total_students: int
    total_courses: int
    total_resources: int  # approved papers, all types together
    resources_by_type: dict[str, int]  # approved papers per exam type (Midsem, Endsem, Lab Test, Tutorials, Quiz)
    recent_activity: list[ActivityOut]  # newest first; the page shows the admin and student lines on separate tabs
