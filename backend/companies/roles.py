"""What each role may do in a company.

Everyone who works at a company has one role there. The same person can be an owner in
one company and a member in another.
"""

from django.db import models


class Role(models.TextChoices):
    OWNER = "OWNER", "Owner"
    MANAGER = "MANAGER", "Manager"
    MEMBER = "MEMBER", "Member"


class Can(models.TextChoices):
    """What a role may do, beyond acting for itself."""

    ACT_FOR_OTHERS = "act_for_others", "Check out, return and book for other people"
    MANAGE_ASSETS = "manage_assets", "Add, change and import equipment"
    MANAGE_PEOPLE = "manage_people", "Add people and invite them"
    VIEW_REPORTS = "view_reports", "See reports and history for the whole company"
    MANAGE_RENTALS = "manage_rentals", "Rent to customers, and see payments"
    TRACK_ITEMS = "track_items", "See where items are, and add trackers"
    MANAGE_WEBHOOKS = "manage_webhooks", "Send events to other systems"
    MANAGE_COMPANY = "manage_company", "Change roles, API keys and company settings"


MANAGER_CAN = frozenset(Can) - {Can.MANAGE_COMPANY}
ROLE_CAN: dict[str, frozenset[Can]] = {
    Role.OWNER: frozenset(Can),
    Role.MANAGER: MANAGER_CAN,
    Role.MEMBER: frozenset(),
}
