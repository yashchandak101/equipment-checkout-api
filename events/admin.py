from django.contrib import admin

from common.admin import ReadOnlyAdmin

from .models import Event


@admin.register(Event)
class EventAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "type", "asset", "actor"]
    list_select_related = ["asset", "actor"]
