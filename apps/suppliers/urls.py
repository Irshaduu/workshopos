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
    path("parts-in-hand/", views.parts_in_hand, name="parts_in_hand"),
    path("parts-in-hand/add/<uuid:key>/", views.add_part, name="add_part"),
    # A part's cards, over the page they were opened from: its shop's, or Parts in hand.
    path("shop-parts/sum/", views.part_sum, name="part_sum"),
    path("shop-parts/<uuid:key>/change/<uuid:change_key>/", views.change_part, name="change_part"),
    path("shop-parts/<uuid:key>/delete/<uuid:change_key>/", views.delete_part, name="delete_part"),
]
