from django.urls import path

from apps.inventory import names_views, views

app_name = "inventory"

urlpatterns = [
    path("stock/", views.stock_list, name="stock_list"),
    path("stock/new/<uuid:key>/", views.new_product, name="new_product"),
    path("stock/change-category/", views.change_category, name="change_category"),
    path("stock/category-names/", names_views.category_names, name="category_names"),
    path("stock/count-history/", views.count_history, name="count_history"),
    path("stock/<uuid:key>/", views.product, name="product"),
    path("stock/<uuid:key>/edit/", views.edit_product, name="edit_product"),
    path("stock/<uuid:key>/keep-price/", views.keep_selling_price, name="keep_selling_price"),
    path("stock/<uuid:key>/turn-off/", views.turn_off_product, name="turn_off_product"),
    path("stock/<uuid:key>/turn-on/", views.turn_on_product, name="turn_on_product"),
    path("stock/<uuid:key>/count/<uuid:count_key>/", views.count_product, name="count_product"),
    path("stock/<uuid:key>/difference/", views.count_difference, name="count_difference"),
]
