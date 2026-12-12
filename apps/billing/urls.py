from django.urls import path

from apps.billing import views

app_name = "billing"

urlpatterns = [
    path("paid-bills/", views.paid_bills, name="paid_bills"),
    path("discount-audit/", views.discount_audit, name="discount_audit"),
    path("job-cards/<uuid:key>/bill/", views.bill, name="bill"),
    path("job-cards/<uuid:key>/bill/pdf/", views.bill_pdf, name="bill_pdf"),
    path("job-cards/<uuid:key>/bill/settle/<uuid:new_key>/", views.settle, name="settle"),
    path(
        "job-cards/<uuid:key>/bill/payments/<uuid:change_key>/",
        views.change_payments,
        name="change_payments",
    ),
    path(
        "job-cards/<uuid:key>/bill/<uuid:bill_key>/cancel/",
        views.cancel_bill,
        name="cancel_bill",
    ),
    path("profile/", views.workshop_profile, name="workshop_profile"),
    path("profile/<uuid:key>/", views.workshop_profile_save, name="workshop_profile_save"),
    path("profile/logo/<uuid:key>/", views.logo, name="logo"),
]
