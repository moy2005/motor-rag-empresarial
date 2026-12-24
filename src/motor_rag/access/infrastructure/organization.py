from datetime import datetime
from uuid import UUID

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.db.models.functions import Lower

from motor_rag.access.application.ports import DepartmentInfo, DepartmentRow, MemberRow
from motor_rag.access.domain.organization import DepartmentRules
from motor_rag.access.domain.policy import AccessScope
from motor_rag.access.domain.roles import DepartmentRole
from motor_rag.access.infrastructure.models import Department, Membership

ADMIN_ROLE = "admin"


def _info(department: Department) -> DepartmentInfo:
    rules = DepartmentRules(department.retention_days, department.writing_allowed)
    return DepartmentInfo(id=department.id, name=department.name, slug=department.slug, rules=rules)


class DjangoOrganization:
    def list_departments(self, only: frozenset[UUID] | None) -> list[DepartmentRow]:
        rows = Department.objects.filter(archived_at__isnull=True)
        if only is not None:
            rows = rows.filter(id__in=only)
        rows = rows.annotate(
            member_count=Count(
                "memberships",
                filter=Q(memberships__user__is_active=True, memberships__user__visit__isnull=True),
            ),
            manager_count=Count(
                "memberships",
                filter=Q(
                    memberships__user__is_active=True,
                    memberships__role=DepartmentRole.MANAGER.value,
                ),
            ),
        ).order_by(Lower("name"))
        return [
            DepartmentRow(
                id=row.id, name=row.name, members=row.member_count, managers=row.manager_count
            )
            for row in rows
        ]

    def list_members(self, department_id: UUID) -> list[MemberRow]:
        rows = (
            # Las visitas de la demo no son parte del equipo.
            Membership.objects.filter(department_id=department_id, user__visit__isnull=True)
            .select_related("user")
            .order_by("-user__is_active", Lower("user__full_name"))
        )
        return [
            MemberRow(
                user_id=row.user.pk,
                full_name=row.user.full_name,
                email=row.user.email,
                role=DepartmentRole(row.role),
                is_active=row.user.is_active,
            )
            for row in rows
        ]

    def active_person_by_email(self, email: str) -> UUID | None:
        user_id: UUID | None = (
            get_user_model()
            .objects.filter(email=email.strip().lower(), is_active=True)
            .values_list("id", flat=True)
            .first()
        )
        return user_id

    def scope_for(self, user_id: UUID) -> AccessScope:
        user = (
            get_user_model().objects.filter(pk=user_id).values("is_active", "platform_role").first()
        )
        if user is None or not user["is_active"]:
            return AccessScope(user_id=user_id, is_active=False)
        rows = Membership.objects.filter(
            user_id=user_id, department__archived_at__isnull=True
        ).values_list("department_id", "role")
        return AccessScope(
            user_id=user_id,
            is_platform_admin=user["platform_role"] == ADMIN_ROLE,
            roles={department_id: DepartmentRole(role) for department_id, role in rows},
        )

    def find_department(self, department_id: UUID) -> DepartmentInfo | None:
        department = Department.objects.filter(pk=department_id, archived_at__isnull=True).first()
        return _info(department) if department else None

    def name_taken(self, name: str, slug: str, *, except_id: UUID | None = None) -> bool:
        same = Department.objects.annotate(lower_name=Lower("name")).filter(
            Q(lower_name=name.lower()) | Q(slug=slug)
        )
        if except_id is not None:
            same = same.exclude(pk=except_id)
        return same.exists()

    def create_department(self, name: str, slug: str) -> DepartmentInfo:
        return _info(Department.objects.create(name=name, slug=slug))

    def rename_department(self, department_id: UUID, name: str, slug: str) -> None:
        Department.objects.filter(pk=department_id).update(name=name, slug=slug)

    def set_rules(self, department_id: UUID, rules: DepartmentRules) -> None:
        Department.objects.filter(pk=department_id).update(
            retention_days=rules.retention_days, writing_allowed=rules.writing_allowed
        )

    def archive_department(self, department_id: UUID, now: datetime) -> None:
        Department.objects.filter(pk=department_id, archived_at__isnull=True).update(
            archived_at=now
        )

    def role_of(self, user_id: UUID, department_id: UUID) -> DepartmentRole | None:
        role = (
            Membership.objects.filter(user_id=user_id, department_id=department_id)
            .values_list("role", flat=True)
            .first()
        )
        return DepartmentRole(role) if role else None

    def set_role(self, user_id: UUID, department_id: UUID, role: DepartmentRole) -> None:
        Membership.objects.update_or_create(
            user_id=user_id, department_id=department_id, defaults={"role": role.value}
        )

    def remove_member(self, user_id: UUID, department_id: UUID) -> bool:
        deleted, _ = Membership.objects.filter(
            user_id=user_id, department_id=department_id
        ).delete()
        return deleted > 0

    def is_active_person(self, user_id: UUID) -> bool:
        return get_user_model().objects.filter(pk=user_id, is_active=True).exists()
