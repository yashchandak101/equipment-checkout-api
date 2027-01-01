"""A shop with something going on in it: paid, picked up, late, and back.

The rentals go through the same rules as real ones, and through the practice bank. They only
think that it's another day.
"""

import math
from collections.abc import Callable, Iterator
from datetime import datetime, time, timedelta
from random import Random
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

from django.utils import timezone

from common import clock
from companies.models import Company
from core.models import Asset, CheckOut, Employee
from core.services import return_checkout
from money import cash, payouts
from money import services as money
from money.models import CashChange, PracticeOrder, Provider, Refund
from money.providers import name_of, practice

from . import agreements, identity, services
from .models import IdKind, Product, Rental, Shop, shop_of
from .payments import ask_provider
from .quotes import today_at
from .shelf import free_slugs

# Rupees for a day, for a week, and as a deposit.
PRICES = {
    "Sony A7 III": (1800, 9000, 15000),
    "Sony FX3": (3500, 17500, 30000),
    "Canon R5": (2800, 14000, 25000),
    "Canon C70": (5500, 27500, 45000),
    "GoPro Hero 12": (600, 3000, 4000),
    "Fuji X-T5": (1500, 7500, 12000),
    "24-70mm f/2.8": (900, 4500, 10000),
    "70-200mm f/2.8": (1100, 5500, 12000),
    "50mm f/1.4": (500, 2500, 4000),
    "16-35mm f/4": (800, 4000, 8000),
    "100mm macro": (700, 3500, 6000),
    "LED panel 60W": (400, 2000, 3000),
    "LED panel 120W": (700, 3500, 5000),
    "Softbox kit": (350, None, 2000),
    "Tube light": (450, None, 2500),
    "Ring light": (250, None, 1500),
    "Shotgun mic": (400, 2000, 3000),
    "Wireless mic set": (650, 3250, 5000),
    "Field recorder": (500, 2500, 4000),
    "Mapping drone": (6000, 30000, 60000),
    "Camera drone": (3000, 15000, 30000),
    "Mini drone": (1500, None, 15000),
}
# What belongs to each one and can get lost, and what a new one costs in rupees.
PARTS = {
    "Sony A7 III": (["Battery", "Charger", "Strap", "Body cap"], 150_000),
    "Sony FX3": (["2 batteries", "Charger", "Handle", "Body cap"], 340_000),
    "Canon R5": (["Battery", "Charger", "Strap", "Body cap"], 300_000),
    "Canon C70": (["2 batteries", "Charger", "Handle", "Body cap"], 430_000),
    "GoPro Hero 12": (["Battery", "Case", "USB cable"], 38_000),
    "Fuji X-T5": (["Battery", "USB cable", "Strap", "Body cap"], 160_000),
    "24-70mm f/2.8": (["Front cap", "Rear cap", "Hood"], 180_000),
    "70-200mm f/2.8": (["Front cap", "Rear cap", "Hood", "Pouch"], 210_000),
    "50mm f/1.4": (["Front cap", "Rear cap", "Hood"], 45_000),
    "16-35mm f/4": (["Front cap", "Rear cap", "Hood"], 90_000),
    "100mm macro": (["Front cap", "Rear cap"], 75_000),
    "LED panel 60W": (["Power supply", "Stand"], 14_000),
    "LED panel 120W": (["Power supply", "Stand", "Remote"], 28_000),
    "Softbox kit": (["2 stands", "2 bulbs", "Bag"], 9_000),
    "Tube light": (["Power supply", "Remote"], 18_000),
    "Ring light": (["Power supply", "Stand"], 6_000),
    "Shotgun mic": (["Windshield", "Cable"], 24_000),
    "Wireless mic set": (["2 transmitters", "Receiver", "Charging case"], 32_000),
    "Field recorder": (["Memory card", "USB cable"], 30_000),
    "Mapping drone": (["3 batteries", "Charger", "Controller", "8 propellers"], 1_200_000),
    "Camera drone": (["3 batteries", "Charger", "Controller", "4 propellers"], 190_000),
    "Mini drone": (["2 batteries", "Charger", "Controller"], 75_000),
}
# The price for a day and a week, the deposit, and what's in it. One by one, it costs more.
KITS = {
    "Interview kit": (
        (2700, 13500, 20000),
        {"Fuji X-T5": 1, "50mm f/1.4": 1, "LED panel 60W": 2, "Wireless mic set": 1},
        "A camera, two lights and two wireless microphones. Everything for one person in front of"
        " the camera, and it fits into one bag.",
    ),
    "Podcast kit": (
        (750, 3750, 6000),
        {"Field recorder": 1, "Shotgun mic": 1},
        "Record a conversation anywhere, with a sound that people like to listen to.",
    ),
}
TERMS = """\
1. Check the items before you leave. If something is wrong, tell us right away.
2. Nobody else uses the items, and they stay in Madhya Pradesh unless we agreed on more.
3. If something is stolen, go to the police first, and then call us on the same day.
4. Drones only fly where the rules allow it, and only with someone who has a licence.
5. You delete your own pictures. We format every memory card that comes back."""
ABOUT = (
    "We rent out the cameras, lenses, lights and drones that we shoot with ourselves."
    " Everything is cleaned and tested before you pick it up."
)
# These items are only for customers, so nobody at the company had them in the last weeks.
FOR_CUSTOMERS = {"CAM-008", "LEN-007", "LIG-007", "AUD-006", "AUD-007", "AUD-008", "DRO-004"}


def open_shop(company: Company, assets: list[Asset], manager: Employee) -> None:
    shop = shop_of(company)
    shop.is_open = True
    shop.about = ABOUT
    shop.address = "14 Vijay Nagar, Indore 452010"
    shop.phone = shop.whatsapp = "+91 731 555 0100"
    shop.legal_name = f"{company.name} LLP"
    shop.gstin = "23AAAAA0000A1Z5"
    shop.upi_id = "northlight@example"
    shop.needs_signature = shop.needs_id = True
    shop.terms = TERMS
    shop.save()
    products = Product.objects.bulk_create(
        Product(
            company=company,
            name=name,
            slug=free_slugs(company.pk, [name])[0],
            category=next(asset.category for asset in assets if asset.name == name),
            daily_price=daily * 100,
            weekly_price=weekly * 100 if weekly else None,
            deposit=deposit * 100,
            # Since September 2025, all drones have 5%, with a camera or without one.
            gst_percent=5 if "drone" in name else 18,
            parts=PARTS[name][0],
            worth=PARTS[name][1] * 100,
            is_published=True,
        )
        for name, (daily, weekly, deposit) in PRICES.items()
        if any(asset.name == name for asset in assets)
    )
    product_of = {product.name: product for product in products}
    for asset in assets:
        asset.product = product_of.get(asset.name)
    Asset.objects.bulk_update(assets, ["product"])
    for name, ((daily, weekly, deposit), contents, description) in KITS.items():
        kit = Product.objects.create(
            company=company,
            name=name,
            slug=free_slugs(company.pk, [name])[0],
            description=description,
            category=product_of[next(iter(contents))].category,
            daily_price=daily * 100,
            weekly_price=weekly * 100,
            deposit=deposit * 100,
            is_published=True,
        )
        services.set_contents(
            kit, {product_of[one].slug: quantity for one, quantity in contents.items()}
        )
    if name_of(company) == Provider.PRACTICE:
        Play(shop, {asset.asset_tag: asset for asset in assets}, manager).run()


# Someone who rents for a film company in Mumbai: with a GST number, and from another state.
COMPANY_CUSTOMER = {"Dev Malhotra": ("MH", "27AAAAA0000A1Z5", "8 Link Road, Andheri, Mumbai")}


class Visit(NamedTuple):
    """One rental. "-3" is three days ago."""

    tags: str
    customer: str
    first: int
    days: int
    # When it came back. None means that it's still with them, or that they haven't come yet.
    back: int | None = None
    damage: int = 0
    is_closed: bool = True
    # How they paid at the counter. None means that they rented online.
    by_hand: Provider | None = None
    # In rupees. The others paid everything.
    paid: int | None = None
    kit: str = ""


VISITS = [
    Visit("DRO-004", "Meher Shah", first=-83, days=2, back=-82),
    Visit("CAM-008", "Dev Malhotra", first=-71, days=7, back=-65),
    Visit("LIG-007", "Tara Pillai", first=-58, days=3, back=-56, by_hand=Provider.CASH),
    Visit("DRO-004", "Nandini Rao", first=-45, days=3, back=-42),
    Visit("CAM-008", "Vikram Desai", first=-38, days=3, back=-36, damage=1200),
    Visit("AUD-007", "Ira Joshi", first=-29, days=4, back=-26, by_hand=Provider.UPI),
    Visit("AUD-008 AUD-006", "Ira Joshi", first=-21, days=3, back=-19, kit="Podcast kit"),
    Visit("LEN-007", "Dev Malhotra", first=-17, days=7, back=-11),
    Visit("DRO-004", "Meher Shah", first=-12, days=2, back=-11),
    # What's going on right now: a late one, one that came back late, and a few without problems.
    Visit("LIG-007", "Zoya Khan", first=-4, days=2),
    Visit("AUD-007", "Neel Kapoor", first=-4, days=3, back=0, is_closed=False),
    Visit("LEN-007", "Rahul Verma", first=-1, days=4, by_hand=Provider.CASH, paid=6000),
    Visit("DRO-004", "Ananya Bose", first=-2, days=2, back=-1),
    Visit("CAM-008", "Kavya Menon", first=1, days=2),
]


def scribble(chance: Random) -> list[int]:
    """Loops that get smaller, like most signatures."""
    loops, height, lean = chance.uniform(4, 7), chance.randint(60, 100), chance.randint(30, 70)
    line = []
    for step in range(90):
        way = step / 89
        turn = way * loops * math.tau
        line.append(round(220 + 560 * way + lean * math.sin(turn)))
        line.append(round(150 - height * (1 - 0.7 * way) * math.cos(turn)))
    return line


class Play:
    """Lets customers rent, one step after the other, on the days when it happened.

    The order matters. Invoices have numbers without a gap, and nobody can write into the past.
    """

    def __init__(self, shop: Shop, assets: dict[str, Asset], manager: Employee) -> None:
        self.shop, self.assets, self.manager = shop, assets, manager
        self.now = timezone.now()
        self.today = today_at(shop)

    def run(self) -> None:
        steps: list[tuple[datetime, Callable[[], object]]] = []
        for number, visit in enumerate(VISITS):
            steps += self.steps_of(visit, minute=number * 4)
        # The bank sends what came in on one day on the next one.
        paid_on = {visit.first - 2 for visit in VISITS}
        closed_on = {visit.back for visit in VISITS if visit.back is not None and visit.is_closed}
        steps += [(self.at(day + 1, 6), self.get_paid) for day in paid_on | closed_on]
        steps += [
            (self.at(-62, 10), lambda: self.count_cash(3000)),
            (self.at(-50, 19), lambda: self.move_cash(CashChange.Kind.BANK, -2400)),
            (self.at(-8, 17), lambda: self.move_cash(CashChange.Kind.SPENT, -340, "Gaffer tape")),
            (self.at(-1, 19, 30), lambda: self.count_cash(missing=50)),
        ]
        for moment, step in sorted(steps, key=lambda one: one[0]):
            with clock.pretending(moment):
                step()

    def steps_of(
        self, visit: Visit, minute: int
    ) -> Iterator[tuple[datetime, Callable[[], object]]]:
        rentals: list[Rental] = []
        yield self.at(visit.first - 2, 11, minute), lambda: rentals.append(self.rent(visit))
        if visit.first <= 0:
            yield self.at(visit.first, 10, minute), lambda: self.hand_over(rentals[0], visit)
        if visit.back is not None:
            yield self.at(visit.back, 16, minute), lambda: self.bring_back(rentals[0])
            if visit.is_closed:
                yield self.at(visit.back, 17, minute), lambda: self.close(rentals[0], visit)

    def at(self, day: int, hour: int, minute: int = 0) -> datetime:
        """Nothing has happened in the future yet, such as at 4 pm today."""
        zone = ZoneInfo(self.shop.company.timezone)
        moment = datetime.combine(self.today + timedelta(days=day), time(hour, minute), zone)
        return min(moment, self.now)

    def rent(self, visit: Visit) -> Rental:
        items = [self.assets[tag] for tag in visit.tags.split()]
        product = items[0].product
        if visit.kit:
            product = Product.objects.get(company=self.shop.company, name=visit.kit)
        assert product is not None  # noqa: S101
        first = self.today + timedelta(days=visit.first)
        email = f"{visit.customer.split()[0].lower()}@{self.shop.company.slug}.example"
        names = sorted({other.customer for other in VISITS})
        here = (self.shop.state, "", "22 Palasia Square, Indore")
        state, gstin, address = COMPANY_CUSTOMER.get(visit.customer, here)
        wish: dict[str, Any] = {
            "wanted": {product.slug: 1},
            "first_day": first,
            "last_day": first + timedelta(days=visit.days - 1),
            "customer": {
                "full_name": visit.customer,
                "email": email,
                "phone": f"+91 98260 555{names.index(visit.customer):02}",
                "address": address,
                "gstin": gstin,
                "state": state,
            },
            "request_key": f"demo-{items[0].asset_tag}-{first}",
        }
        if visit.by_hand:
            rental = services.rent_at_counter(self.shop, **wish, actor=self.manager)
            amount = visit.paid * 100 if visit.paid else rental.total
            return services.take_payment(
                rental.pk, amount=amount, provider=visit.by_hand, actor=self.manager
            )
        rental = services.hold(self.shop, **wish)
        # Another one may be with a colleague right now. This one is always here, so that a visitor
        # can hand it over.
        for item in items:
            rental.reservations.filter(asset__product=item.product).update(asset=item)
        payment = services.next_payment(rental)
        practice.pay(PracticeOrder.objects.get(order_number=payment.order_number))
        ask_provider(payment)
        return rental

    def hand_over(self, rental: Rental, visit: Visit) -> None:
        customer = rental.customer
        chance = Random(customer.full_name)  # noqa: S311
        if customer.id_seen_at is None:
            kind = chance.choice([IdKind.DRIVING, IdKind.AADHAAR, IdKind.PASSPORT])
            ending = f"{chance.randrange(10_000):04}"
            identity.saw_id(customer.pk, kind=kind, ending=ending, actor=self.manager)
        tags = visit.tags.split()
        content, _ = agreements.draft(rental, tags, {})
        services.hand_over(
            rental.pk,
            tags,
            actor=self.manager,
            pays_later=bool(visit.paid),
            signature={
                "name": customer.full_name,
                "strokes": [scribble(chance)],
                "fingerprint": agreements.fingerprint_of(content),
            },
        )

    def bring_back(self, rental: Rental) -> None:
        for checkout in CheckOut.objects.filter(rental=rental):
            return_checkout(checkout.pk, actor=self.manager)

    def close(self, rental: Rental, visit: Visit) -> None:
        services.close(
            rental.pk,
            damage_fee=visit.damage * 100,
            actor=self.manager,
            pay_back_by=visit.by_hand,
        )
        # Usually, a worker does this. But then the deposit would come back today.
        for refund in Refund.objects.filter(payment__rental=rental, status="PENDING"):
            money.send_refund(refund.pk)

    def count_cash(self, rupees: int | None = None, missing: int = 0) -> None:
        company_id = self.shop.company_id
        expected = cash.in_the_box(company_id)
        counted = expected - missing * 100 if rupees is None else rupees * 100
        note = "Probably the tea for the crew" if missing else ""
        cash.count(company_id, counted, expected=expected, note=note, by=self.manager)

    def move_cash(self, kind: CashChange.Kind, rupees: int, note: str = "") -> None:
        cash.move(self.shop.company_id, kind, rupees * 100, note=note, by=self.manager)

    def get_paid(self) -> None:
        bank = practice.PracticeBank(self.shop.company_id)
        for payout in bank.payouts_on(clock.now().date()):
            payouts.accept(self.shop.company_id, Provider.PRACTICE, payout)
