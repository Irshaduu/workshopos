from django.urls import path

from apps.suppliers import views

app_name = "suppliers"

urlpatterns = [
    path("spare-shops/", views.spare_shops, name="spare_shops"),
    path("spare-shops/new/<uuid:key>/", views.new_shop, name="new_shop"),
    path("spare-shops/<uuid:key>/", views.shop, name="shop"),
    path("spare-shops/<uuid:key>/edit/", views.edit_shop, name="edit_shop"),
    path("spare-shops/<uuid:key>/turn-off/", views.turn_off_shop, name="turn_off_shop"),
    path("spare-shops/<uuid:key>/turn-on/", views.turn_on_shop, name="turn_on_shop"),
]
