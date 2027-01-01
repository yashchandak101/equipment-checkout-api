from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import customer_views, shop_views, views

router = DefaultRouter()
router.include_root_view = False
router.register("products", views.ProductViewSet, basename="product")
router.register("rentals", views.RentalViewSet, basename="rental")
router.register("customers", customer_views.CustomerViewSet, basename="customer")

in_a_shop = [
    path("", shop_views.ShopFrontView.as_view(), name="shop"),
    path("products/", shop_views.ShopProductsView.as_view(), name="shop-products"),
    path("products/<slug:product>/", shop_views.ShopProductView.as_view(), name="shop-product"),
    path("quote/", shop_views.QuoteView.as_view(), name="shop-quote"),
    path("rentals/", shop_views.RentView.as_view(), name="shop-rent"),
]
with_a_link = [
    path("", shop_views.CustomerRentalView.as_view(), name="rental-link"),
    path("pay/", shop_views.PayView.as_view(), name="rental-link-pay"),
    path("paid/", shop_views.PaidView.as_view(), name="rental-link-paid"),
    path("cancel/", shop_views.CancelView.as_view(), name="rental-link-cancel"),
    path("agreement/", shop_views.AgreementView.as_view(), name="rental-link-agreement"),
    path(
        "agreements/<uuid:agreement>/", shop_views.SignedView.as_view(), name="rental-link-signed"
    ),
]

urlpatterns = [
    path("shops/<slug:shop>/", include(in_a_shop)),
    path("rental-links/<str:token>/", include(with_a_link)),
    path(
        "payment-webhooks/<slug:shop>/<slug:provider>/",
        shop_views.PaymentWebhookView.as_view(),
        name="payment-webhook",
    ),
    path(
        "practice-bank/<slug:order_number>/",
        shop_views.PracticeBankView.as_view(),
        name="practice-bank",
    ),
    path(
        "shop-photos/<uuid:photo>/<slug:size>/",
        shop_views.ShopPhotoView.as_view(),
        name="shop-photo",
    ),
    path("shop/", views.MyShopView.as_view(), name="my-shop"),
    path("", include(router.urls)),
]
