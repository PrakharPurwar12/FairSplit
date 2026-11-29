from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from ml.services import update_task_prediction
from notifications.models import Notification
from project.models import Project, ProjectMember
from skills.models import Skill, UserSkill
from tasks.models import AssignmentHistory, Task, TaskAssignment, TaskSkill

User = get_user_model()

SENTINEL_PROJECT_TITLE = "FairSplit Cloud & SRE Platform"


class Command(BaseCommand):
    help = (
        "Idempotently seed realistic demo projects, team members, skills, "
        "assigned/unassigned tasks, and ML risk predictions without overwriting existing data."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--manager",
            type=str,
            default="",
            help="Username of the manager account to attach demo projects to.",
        )

    def _resolve_manager(self, requested_username):
        if requested_username:
            user = User.objects.filter(username=requested_username).first()
            if user:
                return user

        manager = User.objects.filter(role="manager").order_by("id").first()
        if manager:
            return manager

        manager = User.objects.filter(is_superuser=False).order_by("id").first()
        if manager:
            manager.role = "manager"
            manager.is_onboarded = True
            manager.save(update_fields=["role", "is_onboarded"])
            return manager

        user, created = User.objects.get_or_create(
            username="prakhar_demo",
            defaults={
                "first_name": "Prakhar",
                "last_name": "Purwar",
                "email": "prakhar.demo@fairsplit.local",
                "role": "manager",
                "experience": 4,
                "availability_hours": 40,
                "is_onboarded": True,
            },
        )
        if created:
            user.set_password("FairSplit@Demo2026")
            user.save()
        return user

    @transaction.atomic
    def handle(self, *args, **options):
        manager = self._resolve_manager(options.get("manager", "").strip())

        if Project.objects.filter(manager=manager, title=SENTINEL_PROJECT_TITLE).exists():
            self.stdout.write(
                self.style.SUCCESS(
                    f"Demo data already present for manager '{manager.username}' — preserving all existing data."
                )
            )
            return

        today = timezone.now().date()

        # 1. Skills catalogue
        skill_names = [
            "Python",
            "Django",
            "React",
            "PostgreSQL",
            "Docker",
            "AWS",
            "Nagios",
            "Ansible",
            "Machine Learning",
            "Playwright",
        ]
        skills = {}
        for name in skill_names:
            skill_obj, _ = Skill.objects.get_or_create(name=name)
            skills[name] = skill_obj

        # 2. Demo developer team
        member_specs = [
            {
                "username": "aarav_sharma",
                "first_name": "Aarav",
                "last_name": "Sharma",
                "email": "aarav.sharma@fairsplit.local",
                "experience": 4,
                "proj_role": "backend",
                "skills": {"Python": 5, "Django": 5, "PostgreSQL": 4, "Docker": 4, "AWS": 3},
            },
            {
                "username": "ananya_verma",
                "first_name": "Ananya",
                "last_name": "Verma",
                "email": "ananya.verma@fairsplit.local",
                "experience": 3,
                "proj_role": "frontend",
                "skills": {"React": 5, "Docker": 3, "Python": 2},
            },
            {
                "username": "rohan_patel",
                "first_name": "Rohan",
                "last_name": "Patel",
                "email": "rohan.patel@fairsplit.local",
                "experience": 5,
                "proj_role": "fullstack",
                "skills": {"AWS": 5, "Docker": 5, "Nagios": 5, "Ansible": 5, "PostgreSQL": 3},
            },
            {
                "username": "meera_iyer",
                "first_name": "Meera",
                "last_name": "Iyer",
                "email": "meera.iyer@fairsplit.local",
                "experience": 4,
                "proj_role": "ml",
                "skills": {"Python": 5, "Machine Learning": 5, "PostgreSQL": 4, "Django": 3},
            },
            {
                "username": "kabir_mehta",
                "first_name": "Kabir",
                "last_name": "Mehta",
                "email": "kabir.mehta@fairsplit.local",
                "experience": 2,
                "proj_role": "tester",
                "skills": {"Playwright": 5, "Python": 4, "React": 3, "Docker": 3},
            },
        ]

        members_by_username = {}
        for spec in member_specs:
            user, created = User.objects.get_or_create(
                username=spec["username"],
                defaults={
                    "first_name": spec["first_name"],
                    "last_name": spec["last_name"],
                    "email": spec["email"],
                    "role": "member",
                    "experience": spec["experience"],
                    "availability_hours": 40,
                    "is_onboarded": True,
                },
            )
            if created:
                user.set_password("Member@FairSplit2026")
                user.save()

            for sname, prof in spec["skills"].items():
                UserSkill.objects.get_or_create(
                    user=user,
                    skill=skills[sname],
                    defaults={"proficiency": prof},
                )
            members_by_username[spec["username"]] = (user, spec["proj_role"], list(spec["skills"].keys()))

        # 3. Projects & Tasks
        project_specs = [
            {
                "title": "FairSplit Cloud & SRE Platform",
                "description": (
                    "Production project workload balancer with Nagios Core 4 monitoring, "
                    "NRPE metrics, Ansible automated self-healing, and Docker Compose on AWS EC2."
                ),
                "start_offset": -20,
                "end_offset": 25,
                "status": "active",
                "tasks": [
                    {
                        "title": "Configure Nagios Core 4 & NRPE Container Checks",
                        "description": "Set up hardened NRPE plugins for frontend, backend, postgres, disk, memory, and load.",
                        "estimated_hours": "8.00",
                        "actual_hours": "7.50",
                        "difficulty": 4,
                        "priority": "high",
                        "deadline_offset": 5,
                        "status": "completed",
                        "completion": 100,
                        "assignee": "rohan_patel",
                        "skills": [("Nagios", 5), ("Docker", 4)],
                    },
                    {
                        "title": "Implement Ansible Self-Healing Remediation Playbook",
                        "description": "Automate container restart and post-recovery HTTP 200 verification on HARD CRITICAL alerts.",
                        "estimated_hours": "10.00",
                        "actual_hours": "9.00",
                        "difficulty": 5,
                        "priority": "high",
                        "deadline_offset": 8,
                        "status": "completed",
                        "completion": 100,
                        "assignee": "rohan_patel",
                        "skills": [("Ansible", 5), ("Docker", 4)],
                    },
                    {
                        "title": "Build Real-Time Risk Analytics Dashboard UI",
                        "description": "Create interactive project KPIs, member workload bars, and ML risk charts in React 19.",
                        "estimated_hours": "12.00",
                        "actual_hours": "7.50",
                        "difficulty": 4,
                        "priority": "high",
                        "deadline_offset": 10,
                        "status": "progress",
                        "completion": 65,
                        "assignee": "ananya_verma",
                        "skills": [("React", 5)],
                    },
                    {
                        "title": "Optimize PostgreSQL Indexes & Query Performance",
                        "description": "Add composite indexes on task status, risk, and deadlines to speed up dashboard APIs.",
                        "estimated_hours": "6.00",
                        "actual_hours": "5.50",
                        "difficulty": 3,
                        "priority": "medium",
                        "deadline_offset": 12,
                        "status": "review",
                        "completion": 90,
                        "assignee": "aarav_sharma",
                        "skills": [("PostgreSQL", 5), ("Django", 4)],
                    },
                    {
                        "title": "Tune Random Forest Delivery Risk Classifier",
                        "description": "Retrain and calibrate Scikit-Learn Random Forest confidence thresholds across sprint tasks.",
                        "estimated_hours": "18.00",
                        "actual_hours": "3.00",
                        "difficulty": 5,
                        "priority": "high",
                        "deadline_offset": 2,
                        "status": "progress",
                        "completion": 15,
                        "assignee": "meera_iyer",
                        "skills": [("Machine Learning", 5), ("Python", 5)],
                    },
                    {
                        "title": "Write Automated Playwright Kanban & Auth Tests",
                        "description": "Verify end-to-end login, Kanban status transitions, and invitation acceptance flows.",
                        "estimated_hours": "8.00",
                        "actual_hours": "4.00",
                        "difficulty": 3,
                        "priority": "medium",
                        "deadline_offset": 14,
                        "status": "progress",
                        "completion": 50,
                        "assignee": "kabir_mehta",
                        "skills": [("Playwright", 5), ("Python", 3)],
                    },
                    {
                        "title": "Add Container Metrics Health Summary Exporter",
                        "description": "Expose structured Docker resource telemetry for Ops observability dashboards.",
                        "estimated_hours": "6.00",
                        "actual_hours": "0.00",
                        "difficulty": 3,
                        "priority": "medium",
                        "deadline_offset": 18,
                        "status": "todo",
                        "completion": 0,
                        "assignee": None,
                        "skills": [("Docker", 4), ("Python", 4)],
                    },
                ],
            },
            {
                "title": "FinPulse AI Analytics Suite",
                "description": (
                    "Real-time portfolio analytics, JWT authentication, anomaly scoring, and "
                    "automated executive reporting built with Django REST Framework and React."
                ),
                "start_offset": -14,
                "end_offset": 30,
                "status": "active",
                "tasks": [
                    {
                        "title": "JWT Token Rotation & OAuth2 Handshake API",
                        "description": "Implement SimpleJWT refresh blacklisting and secure OAuth token exchange endpoints.",
                        "estimated_hours": "8.00",
                        "actual_hours": "8.00",
                        "difficulty": 4,
                        "priority": "high",
                        "deadline_offset": 4,
                        "status": "completed",
                        "completion": 100,
                        "assignee": "aarav_sharma",
                        "skills": [("Django", 5), ("Python", 4)],
                    },
                    {
                        "title": "Interactive Portfolio Breakdown Dashboard",
                        "description": "Build responsive financial allocation charts and task milestone trackers.",
                        "estimated_hours": "10.00",
                        "actual_hours": "6.50",
                        "difficulty": 3,
                        "priority": "medium",
                        "deadline_offset": 11,
                        "status": "progress",
                        "completion": 70,
                        "assignee": "ananya_verma",
                        "skills": [("React", 5)],
                    },
                    {
                        "title": "Anomaly Detection Feature Engineering Pipeline",
                        "description": "Extract time-window velocity features for high-priority slippage alerts.",
                        "estimated_hours": "16.00",
                        "actual_hours": "2.50",
                        "difficulty": 5,
                        "priority": "high",
                        "deadline_offset": 1,
                        "status": "progress",
                        "completion": 10,
                        "assignee": "meera_iyer",
                        "skills": [("Machine Learning", 5), ("Python", 5)],
                    },
                    {
                        "title": "AWS SSM Parameter Store & Security Hardening",
                        "description": "Enforce strict SG boundaries and host-key pinning between Ops and App tiers.",
                        "estimated_hours": "6.00",
                        "actual_hours": "5.00",
                        "difficulty": 4,
                        "priority": "high",
                        "deadline_offset": 9,
                        "status": "review",
                        "completion": 85,
                        "assignee": "rohan_patel",
                        "skills": [("AWS", 5), ("Python", 3)],
                    },
                    {
                        "title": "API Load & Regression Test Automation",
                        "description": "Run automated smoke and throttling tests against /api/ endpoints.",
                        "estimated_hours": "5.00",
                        "actual_hours": "0.00",
                        "difficulty": 2,
                        "priority": "low",
                        "deadline_offset": 20,
                        "status": "todo",
                        "completion": 0,
                        "assignee": "kabir_mehta",
                        "skills": [("Playwright", 4), ("Python", 4)],
                    },
                    {
                        "title": "Quarterly Risk Summary Report Generator",
                        "description": "Generate structured sprint risk summaries for project managers.",
                        "estimated_hours": "7.00",
                        "actual_hours": "0.00",
                        "difficulty": 3,
                        "priority": "medium",
                        "deadline_offset": 22,
                        "status": "todo",
                        "completion": 0,
                        "assignee": None,
                        "skills": [("Django", 4), ("React", 3)],
                    },
                ],
            },
            {
                "title": "CampusConnect Mobile Portal",
                "description": (
                    "Collaborative student workspace ready for live AI Task Allocation demonstration "
                    "with skill-weighted unassigned tasks."
                ),
                "start_offset": 0,
                "end_offset": 28,
                "status": "planning",
                "tasks": [
                    {
                        "title": "Design Student Feed & Notification Drawer UI",
                        "description": "Build accessible React components for real-time project alerts.",
                        "estimated_hours": "8.00",
                        "actual_hours": "0.00",
                        "difficulty": 3,
                        "priority": "high",
                        "deadline_offset": 12,
                        "status": "todo",
                        "completion": 0,
                        "assignee": None,
                        "skills": [("React", 5)],
                    },
                    {
                        "title": "Implement Course Enrollment & Timetable REST APIs",
                        "description": "Create DRF viewsets and PostgreSQL migrations for course schedules.",
                        "estimated_hours": "10.00",
                        "actual_hours": "0.00",
                        "difficulty": 4,
                        "priority": "high",
                        "deadline_offset": 14,
                        "status": "todo",
                        "completion": 0,
                        "assignee": None,
                        "skills": [("Django", 5), ("PostgreSQL", 4)],
                    },
                    {
                        "title": "Provision Staging Docker Compose & Nagios Probes",
                        "description": "Configure Nagios health checks and Ansible deployment playbook for staging.",
                        "estimated_hours": "6.00",
                        "actual_hours": "0.00",
                        "difficulty": 3,
                        "priority": "medium",
                        "deadline_offset": 16,
                        "status": "todo",
                        "completion": 0,
                        "assignee": None,
                        "skills": [("Docker", 5), ("Nagios", 4), ("AWS", 4)],
                    },
                    {
                        "title": "Build End-to-End Integration Test Suite",
                        "description": "Automate UI and API verification checks prior to release.",
                        "estimated_hours": "6.00",
                        "actual_hours": "0.00",
                        "difficulty": 2,
                        "priority": "medium",
                        "deadline_offset": 18,
                        "status": "todo",
                        "completion": 0,
                        "assignee": None,
                        "skills": [("Playwright", 5), ("Python", 4)],
                    },
                ],
            },
        ]

        assigned_tasks = []
        created_projects = 0
        created_tasks = 0

        for pspec in project_specs:
            project, p_created = Project.objects.get_or_create(
                manager=manager,
                title=pspec["title"],
                defaults={
                    "description": pspec["description"],
                    "start_date": today + timedelta(days=pspec["start_offset"]),
                    "end_date": today + timedelta(days=pspec["end_offset"]),
                    "status": pspec["status"],
                },
            )
            if p_created:
                created_projects += 1

            for uname, (uobj, proj_role, skill_list) in members_by_username.items():
                ProjectMember.objects.get_or_create(
                    project=project,
                    user=uobj,
                    defaults={"role": proj_role, "skills": skill_list},
                )

            for tspec in pspec["tasks"]:
                task, t_created = Task.objects.get_or_create(
                    project=project,
                    title=tspec["title"],
                    defaults={
                        "description": tspec["description"],
                        "estimated_hours": Decimal(tspec["estimated_hours"]),
                        "actual_hours": Decimal(tspec["actual_hours"]),
                        "difficulty": tspec["difficulty"],
                        "priority": tspec["priority"],
                        "deadline": today + timedelta(days=tspec["deadline_offset"]),
                        "status": tspec["status"],
                        "completion_percentage": tspec["completion"],
                        "created_by": manager,
                    },
                )
                if t_created:
                    created_tasks += 1

                for sname, importance in tspec["skills"]:
                    TaskSkill.objects.get_or_create(
                        task=task,
                        skill=skills[sname],
                        defaults={"importance": importance},
                    )

                assignee_uname = tspec["assignee"]
                if assignee_uname and not hasattr(task, "assignment"):
                    assignee_user = members_by_username[assignee_uname][0]
                    TaskAssignment.objects.create(
                        task=task,
                        assigned_to=assignee_user,
                        assigned_by=manager,
                    )
                    AssignmentHistory.objects.create(
                        task=task,
                        previous_member=None,
                        new_member=assignee_user,
                        changed_by=manager,
                        reason="Initial Sprint Allocation (Skill & Capacity Match)",
                    )
                    assigned_tasks.append(task)

        # 4. Run real ML risk predictions on newly assigned tasks
        for task in assigned_tasks:
            try:
                update_task_prediction(task)
            except Exception as exc:
                self.stderr.write(f"Warning: ML prediction skipped for task '{task.title}': {exc}")

        if not Notification.objects.filter(user=manager).exists():
            Notification.objects.create(
                user=manager,
                title="FairSplit Workspace Ready",
                message=(
                    f"Loaded {created_projects} projects and {created_tasks} tasks "
                    "with real-time Random Forest risk telemetry."
                ),
                notification_type="system",
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {created_projects} projects, {len(members_by_username)} team members, "
                f"and {created_tasks} tasks for manager '{manager.username}'."
            )
        )
