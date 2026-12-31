"""A shop with something going on in it: paid, picked up, late, and back.

The rentals go through the same rules as real ones, and through the practice bank. Then some of
them move a few days into the past.
"""

from datetime import date, timedelta

from companies.models import Company
from core.models import Asset, CheckOut, Employee
from core.services import return_checkout
from money.models import PracticeOrder, Provider
from money.providers import name_of, practice

from . import services
from .models import Product, Rental, Shop, shop_of
from .payments import ask_provider
from .serializers import free_slug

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
ABOUT = (
    "We rent out the cameras, lenses, lights and drones that we shoot with ourselves."
    " Everything is cleaned and tested before you pick it up."
)
# These items are only for customers, so nobody at the company had them in the last weeks.
FOR_CUSTOMERS = {"CAM-008", "LEN-007", "LIG-007", "AUD-007", "DRO-004"}


def open_shop(company: Company, assets: list[Asset], manager: Employee) -> None:
    shop = shop_of(company)
    shop.is_open = True
    shop.about = ABOUT
    shop.address = "14 Vijay Nagar, Indore 452010"
    shop.phone = "+91 731 555 0100"
    shop.legal_name = f"{company.name} LLP"
    shop.gstin = "23AAAAA0000A1Z5"
    shop.save()
    products = Product.objects.bulk_create(
        Product(
            company=company,
            name=name,
            slug=free_slug(company.pk, name),
            category=next(asset.category for asset in assets if asset.name == name),
            daily_price=daily * 100,
            weekly_price=weekly * 100 if weekly else None,
            deposit=deposit * 100,
            is_published=True,
        )
        for name, (daily, weekly, deposit) in PRICES.items()
        if any(asset.name == name for asset in assets)
    )
    product_of = {product.name: product for product in products}
    for asset in assets:
        asset.product = product_of.get(asset.name)
    Asset.objects.bulk_update(assets, ["product"])
    if name_of(company) == Provider.PRACTICE:
        play(shop, {asset.asset_tag: asset for asset in assets}, manager)


def play(shop: Shop, assets: dict[str, Asset], manager: Employee) -> None:
    today = services.today_at(shop)

    def rent(tag: str, name: str, days: int, starts_in: int = 1) -> Rental:
        product = assets[tag].product
        assert product is not None  # noqa: S101
        first = today + timedelta(days=starts_in)
        email = f"{name.split()[0].lower()}@{shop.company.slug}.example"
        rental = services.hold(
            shop,
            wanted={product.slug: 1},
            first_day=first,
            last_day=first + timedelta(days=days - 1),
            customer={
                "full_name": name,
                "email": email,
                "phone": "+91 98260 55501",
                "address": "22 Palasia Square, Indore",
                "gstin": "",
                "state": shop.state,
            },
            request_key=f"demo-{tag}",
        )
        payment = services.next_payment(rental)
        practice.pay(PracticeOrder.objects.get(order_number=payment.order_number))
        ask_provider(payment)
        return rental

    def pick_up(rental: Rental, tag: str, began: date) -> None:
        """They came some days ago. The invoice has those days too, because it's made after this."""
        last = began + timedelta(days=rental.days - 1)
        starts_at, ends_at = shop.hours_from(began, last)
        Rental.objects.filter(pk=rental.pk).update(
            first_day=began,
            last_day=last,
            starts_at=starts_at,
            ends_at=ends_at,
            created_at=starts_at - timedelta(days=2),
        )
        services.hand_over(rental.pk, [tag], actor=manager, at=starts_at)

    def bring_back(rental: Rental) -> None:
        for checkout in CheckOut.objects.filter(rental=rental):
            return_checkout(checkout.pk, actor=manager)

    rent("CAM-008", "Kavya Menon", days=2)
    pick_up(rent("LEN-007", "Rahul Verma", days=4), "LEN-007", today - timedelta(days=1))
    pick_up(rent("LIG-007", "Zoya Khan", days=2), "LIG-007", today - timedelta(days=4))
    late = rent("AUD-007", "Neel Kapoor", days=3)
    pick_up(late, "AUD-007", today - timedelta(days=4))
    bring_back(late)
    done = rent("DRO-004", "Ananya Bose", days=2)
    pick_up(done, "DRO-004", today - timedelta(days=1))
    bring_back(done)
    services.close(done.pk, damage_fee=0, actor=manager)
