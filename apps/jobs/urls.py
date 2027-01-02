from django.urls import path

from apps.jobs import (
    follow_up_views,
    known_plate_views,
    names_views,
    price_views,
    settings_views,
    views,
)

app_name = "jobs"

urlpatterns = [
    path("", views.live_board, name="live_board"),
    path("job-cards/new/", views.job_card_new, name="new"),
    path("job-cards/known-plate/", known_plate_views.known_plate, name="known_plate"),
    path("job-cards/concern-names/", names_views.concern_names, name="concern_names"),
    path("job-cards/job-names/", names_views.job_names, name="job_names"),
    path("job-cards/job-spelling/", names_views.job_spelling, name="job_spelling"),
    path("job-cards/total/", price_views.card_total, name="card_total"),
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
    path("follow-up/", follow_up_views.follow_up_list, name="follow_up_list"),
    path(
        "follow-up/<uuid:key>/not-coming-back/",
        follow_up_views.follow_up_not_coming_back,
        name="not_coming_back",
    ),
    path(
        "job-cards/<uuid:key>/close-follow-up/",
        follow_up_views.job_card_close_follow_up,
        name="close_follow_up",
    ),
    path(
        "job-cards/<uuid:key>/add-inspection/",
        follow_up_views.job_card_add_inspection,
        name="add_inspection",
    ),
    path("settings/", settings_views.workshop_settings, name="workshop_settings"),
    path("settings/markup/", settings_views.markup_line, name="markup_line"),
    path(
        "settings/<uuid:key>/",
        settings_views.workshop_settings_save,
        name="workshop_settings_save",
    ),
]
