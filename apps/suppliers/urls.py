from django.urls import path

from apps.suppliers import names_views, purchase_views, views

app_name = "suppliers"

urlpatterns = [
    path("spare-shops/", views.spare_shops, name="spare_shops"),
    path("spare-shops/new/<uuid:key>/", views.new_shop, name="new_shop"),
    path("spare-shops/cash-purchase/", views.add_cash_purchase, name="add_cash_purchase"),
    path("spare-shops/<uuid:key>/", views.shop, name="shop"),
    path("spare-shops/<uuid:key>/edit/", views.edit_shop, name="edit_shop"),
    path("spare-shops/<uuid:key>/turn-off/", views.turn_off_shop, name="turn_off_shop"),
    path("spare-shops/<uuid:key>/turn-on/", views.turn_on_shop, name="turn_on_shop"),
    path("spare-shops/<uuid:key>/pay/<uuid:new_key>/", views.pay_shop, name="pay_shop"),
    path("spare-shops/<uuid:key>/what-is-left/", views.what_is_left, name="what_is_left"),
    path("spare-shops/<uuid:key>/payments/", views.payments, name="payments"),
    path("spare-shops/<uuid:key>/statement/", views.statement, name="statement"),
    path("spare-shops/<uuid:key>/statement/pdf/", views.statement_pdf, name="statement_pdf"),
    path("stock-shops/", views.stock_shops, name="stock_shops"),
    path("stock-shops/new/<uuid:key>/", views.new_stock_shop, name="new_stock_shop"),
    path("stock-shops/<uuid:key>/", views.stock_shop, name="stock_shop"),
    path("stock-shops/<uuid:key>/edit/", views.edit_stock_shop, name="edit_stock_shop"),
    path("stock-shops/<uuid:key>/turn-off/", views.turn_off_stock_shop, name="turn_off_stock_shop"),
    path("stock-shops/<uuid:key>/turn-on/", views.turn_on_stock_shop, name="turn_on_stock_shop"),
    path("stock-shops/<uuid:key>/pay/<uuid:new_key>/", views.pay_stock_shop, name="pay_stock_shop"),
    path(
        "stock-shops/<uuid:key>/what-is-left/",
        views.stock_shop_what_is_left,
        name="stock_shop_what_is_left",
    ),
    path("stock-shops/<uuid:key>/payments/", views.stock_shop_payments, name="stock_shop_payments"),
    path(
        "stock-shops/<uuid:key>/statement/",
        views.stock_shop_statement,
        name="stock_shop_statement",
    ),
    path(
        "stock-shops/<uuid:key>/statement/pdf/",
        views.stock_shop_statement_pdf,
        name="stock_shop_statement_pdf",
    ),
    path(
        "stock-shops/<uuid:key>/new-purchase/<uuid:new_key>/",
        purchase_views.new_purchase,
        name="new_purchase",
    ),
    path(
        "stock-shops/<uuid:key>/new-product/<uuid:new_key>/",
        purchase_views.new_product_of_purchase,
        name="new_product_of_purchase",
    ),
    path("purchases/<uuid:key>/", purchase_views.purchase, name="purchase"),
    path(
        "purchases/<uuid:key>/change/<uuid:change_key>/",
        purchase_views.change_purchase,
        name="change_purchase",
    ),
    path(
        "purchases/<uuid:key>/delete/<uuid:change_key>/",
        views.delete_purchase,
        name="delete_purchase",
    ),
    path("parts-in-hand/", views.parts_in_hand, name="parts_in_hand"),
    path("parts-in-hand/add/<uuid:key>/", views.add_part, name="add_part"),
    # The delete of a payment or a discount, over its shop's page.
    path(
        "shop-payments/<uuid:key>/delete/<uuid:change_key>/",
        views.delete_payment,
        name="delete_payment",
    ),
    path(
        "stock-shop-payments/<uuid:key>/delete/<uuid:change_key>/",
        views.delete_stock_payment,
        name="delete_stock_payment",
    ),
    path(
        "shop-discounts/<uuid:key>/delete/<uuid:change_key>/",
        views.delete_discount,
        name="delete_discount",
    ),
    # A part's cards, over the page they were opened from: its shop's, or Parts in hand.
    path("shop-parts/sum/", views.part_sum, name="part_sum"),
    path("shop-parts/names/", names_views.part_names, name="part_names"),
    path("shop-parts/spelling/", names_views.part_spelling, name="part_spelling"),
    path("shop-parts/<uuid:key>/change/<uuid:change_key>/", views.change_part, name="change_part"),
    path("shop-parts/<uuid:key>/delete/<uuid:change_key>/", views.delete_part, name="delete_part"),
]
