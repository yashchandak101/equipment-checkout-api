"""A company full of believable data, so there's something to try right away.

On the public site every visitor gets their own, and it's erased after a day. Locally,
`python manage.py seed_demo_data` makes one with fixed accounts.
"""

import random
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from common.ids import uuid7_at
from common.queue import wake
from core.models import Asset, Category, CheckOut, Employee, Location, Reservation
from core.shapes import shape_for
from documents.services import add_examples
from events.models import Event
from rentals.demo import FOR_CUSTOMERS, open_shop
from storeroom.services import set_up
from tracking import kafka
from tracking.demo import add_demo_trackers

from .models import Company
from .roles import Role
from .tenancy import for_company

KEEP_FOR = timedelta(days=1)
DAYS_OF_HISTORY = 90

PEOPLE = [
    ("Meera Iyer", Role.OWNER),
    ("Arjun Rao", Role.MANAGER),
    ("Asha Mehta", Role.MEMBER),
    ("Rohan Gupta", Role.MEMBER),
    ("Priya Nair", Role.MEMBER),
    ("Kabir Singh", Role.MEMBER),
    ("Divya Shah", Role.MEMBER),
    ("Farhan Ali", Role.MEMBER),
]
PLACES = [("Main studio", "Vijay Nagar, Indore"), ("Warehouse", "Sanwer Road, Indore")]
THINGS = {
    "Cameras": ["Sony A7 III", "Sony FX3", "Canon R5", "Canon C70", "GoPro Hero 12", "Fuji X-T5"],
    "Lenses": ["24-70mm f/2.8", "70-200mm f/2.8", "50mm f/1.4", "16-35mm f/4", "100mm macro"],
    "Lights": ["LED panel 60W", "LED panel 120W", "Softbox kit", "Tube light", "Ring light"],
    "Audio": ["Shotgun mic", "Wireless mic set", "Field recorder", "Boom pole", "Audio mixer"],
    "Laptops": ["MacBook Pro 16", "Dell XPS 15", "ThinkPad X1", "ThinkPad P1"],
    "Drones": ["Mapping drone", "Camera drone", "Mini drone"],
    "Vehicles": ["Survey van", "Camera car"],
}
NOTES = ["", "", "", "", "Works fine.", "Battery was low.", "Small scratch on the body."]
# How often each of the members brings something back late. Some people are like that.
HABITS = [0.03, 0.06, 0.1, 0.14, 0.3, 0.5]


class Story:
    """Plays out ninety days at the company, then saves them in a few large inserts."""

    def __init__(self, company: Company, people: list[Employee], assets: list[Asset]) -> None:
        self.company, self.people, self.assets = company, people, assets
        self.chance = random.Random(company.pk)  # noqa: S311
        self.habits = dict(zip(people[2:], self.chance.sample(HABITS, len(HABITS)), strict=True))
        self.now = timezone.now()
        self.checkouts: list[tuple[CheckOut, Asset, Employee]] = []

    def tell(self) -> None:
        for asset in self.assets:
            self.follow(asset)
        self.send_someone_out([a for a in self.assets if a.category.name == "Vehicles"])
        still_out = [checkout for checkout, _, _ in self.checkouts if checkout.returned_at is None]
        for days_late, checkout in enumerate(still_out[:3], start=1):
            checkout.checked_out_at = self.at_hour(10, self.now - timedelta(days=days_late + 4))
            checkout.due_at = self.at_hour(18, self.now - timedelta(days=days_late))
        CheckOut.objects.bulk_create([checkout for checkout, _, _ in self.checkouts])
        out = [asset for checkout, asset, _ in self.checkouts if checkout.returned_at is None]
        for asset in out:
            asset.status = Asset.Status.CHECKED_OUT
        for asset in self.chance.sample([a for a in self.assets if a not in out], 2):
            asset.status = Asset.Status.MAINTENANCE
        Asset.objects.bulk_update(self.assets, ["status"])
        self.book_ahead([asset for asset in self.assets if asset not in out])
        Event.objects.bulk_create(sorted(self.events(), key=lambda event: event.id))

    def follow(self, asset: Asset) -> None:
        """One item, going out and coming back."""
        moment = self.now - timedelta(days=DAYS_OF_HISTORY - self.chance.uniform(0, 10))
        eagerness = self.chance.choice([2, 4, 6, 12])
        while True:
            moment = self.during_work(
                moment + timedelta(days=self.chance.expovariate(1 / eagerness))
            )
            if moment > self.now:
                return
            person = self.chance.choice(self.people[2:])
            days = self.chance.choice([1, 2, 3, 5, 7])
            due = self.at_hour(18, moment + timedelta(days=days))
            back = self.comes_back(person, moment, due, days)
            is_back = back < self.now
            if not is_back and self.holding(person) >= 3:  # Room for a visitor to take more.
                return
            checkout = CheckOut(
                company=self.company,
                asset=asset,
                employee=person,
                checked_out_at=moment,
                due_at=due,
                returned_at=back if is_back else None,
                condition_note=self.chance.choice(NOTES) if is_back else "",
            )
            self.checkouts.append((checkout, asset, person))
            moment = back

    def comes_back(self, person: Employee, start: datetime, due: datetime, days: int) -> datetime:
        """The longer someone has it, the easier it's forgotten."""
        if self.chance.random() < self.habits[person] * (1.5 if days >= 5 else 0.9):
            late = timedelta(hours=1, days=self.chance.expovariate(0.8))
            return self.during_work(due + late)
        in_time = self.during_work(start + (due - start) * self.chance.choice([0.5, 0.8, 0.9, 1]))
        return min(in_time, due)

    def send_someone_out(self, vehicles: list[Asset]) -> None:
        """Most of the time, one of them is out anyway. The map needs something that moves."""
        out = [asset for checkout, asset, _ in self.checkouts if checkout.returned_at is None]
        if any(vehicle in out for vehicle in vehicles):
            return
        van, person = vehicles[0], min(self.people[2:], key=self.holding)
        before = [c.returned_at for c, asset, _ in self.checkouts if asset is van and c.returned_at]
        start = max([*before, self.now - timedelta(hours=2)])
        due = self.now + timedelta(hours=3)
        checkout = CheckOut(
            company=self.company, asset=van, employee=person, checked_out_at=start, due_at=due
        )
        self.checkouts.append((checkout, van, person))

    def at_hour(self, hour: int, moment: datetime) -> datetime:
        local = moment.astimezone(ZoneInfo(self.company.timezone))
        return local.replace(hour=hour, minute=0, second=0, microsecond=0)

    def during_work(self, moment: datetime) -> datetime:
        """The same time, or the next morning. Nobody takes a camera at 3:47 at night."""
        if self.at_hour(9, moment) <= moment <= self.at_hour(18, moment):
            return moment
        morning = self.at_hour(9, moment)
        if morning < moment:
            morning += timedelta(days=1)
        return morning + timedelta(minutes=self.chance.randint(0, 180))

    def holding(self, person: Employee) -> int:
        return sum(p is person and c.returned_at is None for c, _, p in self.checkouts)

    def book_ahead(self, assets: list[Asset]) -> None:
        bookings = []
        for asset in self.chance.sample(assets, min(8, len(assets))):
            day = self.now + timedelta(days=self.chance.randint(1, 12))
            starts_at = self.at_hour(self.chance.choice([9, 10, 14]), day)
            bookings.append(
                Reservation(
                    company=self.company,
                    asset=asset,
                    employee=self.chance.choice(self.people[2:]),
                    starts_at=starts_at,
                    ends_at=self.at_hour(18, day + timedelta(days=self.chance.randint(0, 4))),
                )
            )
        Reservation.objects.bulk_create(bookings)

    def events(self) -> list[Event]:
        events = []
        for checkout, asset, person in self.checkouts:
            steps = [(Event.Type.CHECKED_OUT, checkout.checked_out_at, "CHECKED_OUT")]
            if checkout.returned_at:
                steps.append((Event.Type.RETURNED, checkout.returned_at, "AVAILABLE"))
            for event_type, moment, status in steps:
                data = {
                    "checkout_id": checkout.pk,
                    "asset_tag": asset.asset_tag,
                    "employee_code": person.employee_code,
                    "employee_name": person.full_name,
                    "due_at": checkout.due_at,
                    "condition_note": checkout.condition_note,
                    "asset_status": status,
                }
                events.append(
                    Event(
                        id=uuid7_at(moment),
                        company=self.company,
                        type=event_type,
                        asset=asset,
                        actor=person,
                        data=data,
                        created_at=moment,
                    )
                )
        return events


@transaction.atomic
def create_demo_company(
    *, name: str = "Northlight Studios", password: str | None = None, temporary: bool = True
) -> Employee:
    """Returns the owner. Without a password, nobody can sign in with these accounts."""
    unique = secrets.token_hex(4) if temporary else ""
    company = Company.objects.create(
        name=name,
        slug="-".join(filter(None, [slugify(name), unique])),
        erase_after=timezone.now() + KEEP_FOR if temporary else None,
        predicts_late=True,
        uses_assistant=True,
    )
    with for_company(company.pk):
        owner = fill(company, password)
    transaction.on_commit(lambda: wake("predictions.tasks.learn_from", str(company.pk)))
    return owner


def fill(company: Company, password: str | None) -> Employee:
    people = []
    for number, (full_name, role) in enumerate(PEOPLE, start=1):
        first = full_name.split()[0].lower()
        email = f"{first}@{company.slug}.example"
        people.append(
            Employee(
                company=company,
                user=User.objects.create_user(email, email, password),
                role=role,
                employee_code=f"EMP-{number:03}",
                full_name=full_name,
                email=email,
            )
        )
    Employee.objects.bulk_create(people)
    places = Location.objects.bulk_create(
        Location(company=company, name=place, address=address) for place, address in PLACES
    )
    assets = []
    for category_name, names in THINGS.items():
        category = Category.objects.create(
            company=company,
            name=category_name,
            slug=slugify(category_name),
            shape=shape_for(category_name),
        )
        prefix = category_name[:3].upper()
        for number, thing in enumerate(names * 2, start=1):
            assets.append(
                Asset(
                    company=company,
                    asset_tag=f"{prefix}-{number:03}",
                    name=thing,
                    category=category,
                    location=places[number % 2],
                    serial_number=f"SN{company.pk}{prefix}{number:04}",
                    purchase_date=timezone.localdate() - timedelta(days=30 * number + 100),
                )
            )
    Asset.objects.bulk_create(assets)
    lent = [asset for asset in assets if asset.asset_tag not in FOR_CUSTOMERS]
    Story(company, people, lent).tell()
    open_shop(company, assets, manager=people[1])
    add_examples(company.pk)
    set_up(company.pk)
    if kafka.is_configured():
        add_demo_trackers(company)
    return people[0]
