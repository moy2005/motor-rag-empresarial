from django.contrib import admin

from motor_rag.identity.infrastructure.models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin[User]):
    list_display = ("email", "full_name", "platform_role", "is_active")
    search_fields = ("email", "full_name")
    list_filter = ("platform_role", "is_active")
    readonly_fields = ("id", "date_joined", "last_login")
    exclude = ("password", "groups", "user_permissions")
