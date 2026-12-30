from django.contrib import admin

from common.admin import ReadOnlyAdmin

from .models import Event


@admin.register(Event)
class EventAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "company", "type", "asset", "actor"]
    list_filter = ["company"]
    list_select_related = ["company", "asset", "actor"]
