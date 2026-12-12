from django.urls import path

from apps.jobs import views

app_name = "jobs"

urlpatterns = [
    path("", views.live_board, name="live_board"),
    path("job-cards/new/", views.job_card_new, name="new"),
    path("job-cards/known-plate/", views.known_plate, name="known_plate"),
    path("job-cards/new/<uuid:key>/", views.job_card_create, name="create"),
    path("job-cards/<uuid:key>/", views.job_card_edit, name="edit"),
    path("job-cards/<uuid:key>/cancel/", views.job_card_cancel, name="cancel"),
    path("job-cards/<uuid:key>/no-charge/", views.job_card_no_charge, name="no_charge"),
    path(
        "job-cards/<uuid:key>/undo-no-charge/",
        views.job_card_undo_no_charge,
        name="undo_no_charge",
    ),
    path("job-cards/<uuid:key>/hold/", views.job_card_hold, name="hold"),
    path("job-cards/<uuid:key>/off-hold/", views.job_card_off_hold, name="off_hold"),
    path("completed/", views.completed_list, name="completed_list"),
    path(
        "job-cards/<uuid:key>/mark-completed/",
        views.job_card_mark_completed,
        name="mark_completed",
    ),
    path(
        "job-cards/<uuid:key>/undo-completion/",
        views.job_card_undo_completion,
        name="undo_completion",
    ),
]
