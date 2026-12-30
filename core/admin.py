from django.contrib import admin

from common.admin import ReadOnlyAdmin

from .models import Asset, CheckOut, Employee, Reservation


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ["asset_tag", "name", "category", "status"]
    list_filter = ["category", "status"]
    search_fields = ["asset_tag", "name"]
    # Checking out, returning and finishing maintenance set this.
    readonly_fields = ["status"]


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ["employee_code", "full_name", "email", "is_active"]
    list_filter = ["is_active"]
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
