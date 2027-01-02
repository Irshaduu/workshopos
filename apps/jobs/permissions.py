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
    # The names a concern's and a job's box offer as they are typed: words of the job cards that
    # every role sees already, with no price and no customer (NAME-6).
    "see_names": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # Who the customer is (ROLE-17). It chooses the form.
    "save_customer": {Role.OWNER, Role.OFFICE},
    # What each job costs the customer, and Later, which takes one out of the total (ROLE-16,
    # JOB-73, JOB-75). It chooses the form of a job's row, and only who has it takes a priced job
    # off a card (JOB-77).
    "save_prices": {Role.OWNER, Role.OFFICE},
    "cancel_job_card": {Role.OWNER, Role.OFFICE},
    # No charge ends a free visit (NOCHARGE-15, ROLE-19). Only owners undo it, because the
    # owners decide what is free (NOCHARGE-11, ROLE-21).
    "end_as_no_charge": {Role.OWNER, Role.OFFICE},
    "undo_no_charge": {Role.OWNER},
    # A No charge card's reason may name an amount, and Floor never sees a price (NOCHARGE-7,
    # ROLE-16).
    "see_no_charge_reason": {Role.OWNER, Role.OFFICE},
    # Put On Hold and Take Off Hold, from the live board (BOARD-23).
    "hold_job_card": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # The mechanic is the one who knows the car is finished (COMPLETED-7).
    "mark_completed": {Role.OWNER, Role.OFFICE, Role.FLOOR},
    # An undo can put a second open card on the floor for one car (COMPLETED-14), and the
    # list is Office's and owners' (COMPLETED-21).
    "undo_completion": {Role.OWNER, Role.OFFICE},
    "see_completed_list": {Role.OWNER, Role.OFFICE},
    # The follow-up note and the Follow-up list name the customer, so Floor sees neither
    # (FOLLOW-14, ROLE-17). Close, Add the inspection and Not coming back each close one.
    "see_follow_up": {Role.OWNER, Role.OFFICE},
    "close_follow_up": {Role.OWNER, Role.OFFICE},
    # The page Settings is an owner's (ROLE-21, PART-32). Office reads the markup only off a part's
    # prices, and Floor never does, because it tells what a shop asks (PART-37).
    "see_settings": {Role.OWNER},
    "save_settings": {Role.OWNER},
}
