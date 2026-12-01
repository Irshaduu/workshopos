from django.urls import path

from apps.accounts import views

app_name = "accounts"

urlpatterns = [
    path("sign-in/", views.sign_in, name="sign_in"),
    path("sign-in/code/", views.sign_in_code, name="sign_in_code"),
    path("sign-out/", views.sign_out, name="sign_out"),
    path("logins/", views.logins_and_devices, name="logins_and_devices"),
    path("logins/<uuid:key>/new-code/<uuid:new_key>/", views.link_device, name="link_device"),
    path("logins/devices/<uuid:key>/remove/", views.remove_device, name="remove_device"),
]
