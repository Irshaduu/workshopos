"""What each role may do in jobs (ADR-0026, docs/rules/job-card.md).

Each permission names its roles one by one, never "every role", so a role added later
starts with none of them (ROLE-5).
"""

from apps.accounts.models import Role

PERMISSIONS = {
    "see_live_board": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # A known plate fills a new card for every role (ROLE-15, KNOWN-18).
    "see_known_plate": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    "save_job_card": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # Who the customer is, and the price of the work (ROLE-16, ROLE-17). It chooses the form.
    "save_customer_and_labour": {Role.OWNER, Role.OFFICE},
    "cancel_job_card": {Role.OWNER, Role.OFFICE},
    # Put On Hold and Take Off Hold, from the live board (BOARD-23).
    "hold_job_card": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # The mechanic is the one who knows the car is finished (COMPLETED-7).
    "mark_completed": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # An undo can put a second open card on the floor for one car (COMPLETED-14), and the
    # list is Office's and owners' (COMPLETED-21).
    "undo_completion": {Role.OWNER, Role.OFFICE},
    "see_completed_list": {Role.OWNER, Role.OFFICE},
}
