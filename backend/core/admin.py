from django.contrib import admin

from common.admin import ReadOnlyAdmin

from .models import Asset, Category, CheckOut, Employee, Location, Reservation


@admin.register(Category, Location)
class NamedAdmin(admin.ModelAdmin):
    list_display = ["name", "company"]
    list_filter = ["company"]


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ["asset_tag", "name", "company", "category", "status"]
    list_filter = ["company", "status"]
    list_select_related = ["company", "category"]
    search_fields = ["asset_tag", "name"]
    # Checking out, returning and finishing maintenance set this.
    readonly_fields = ["status"]


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ["employee_code", "full_name", "company", "role", "is_active"]
    list_filter = ["company", "role", "is_active"]
    list_select_related = ["company"]
    search_fields = ["employee_code", "full_name", "email"]
    raw_id_fields = ["user"]


@admin.register(CheckOut)
class CheckOutAdmin(ReadOnlyAdmin):
    list_display = ["id", "asset", "employee", "checked_out_at", "due_at", "returned_at"]
    list_select_related = ["asset", "employee"]


@admin.register(Reservation)
class ReservationAdmin(ReadOnlyAdmin):
    list_display = ["id", "asset", "employee", "starts_at", "ends_at", "status"]
    list_select_related = ["asset", "employee"]
    list_filter = ["status"]
