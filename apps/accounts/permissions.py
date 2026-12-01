"""What each role may do in accounts (ADR-0026, ADR-0027).

Each permission names its roles one by one, never "every role", so a role
added later starts with none of them (ROLE-5). Seeing the logins and changing
them are different permissions, so a read-only role added later can never
make a code or remove a device.
"""

from apps.accounts.models import Role

PERMISSIONS = {
    # How a login signs in: with its email and an emailed code. Every other login
    # signs in with a device code that an owner made (SIGN-3, SIGN-50). The sign-in
    # and the sign-out card ask it, never a role's name (ROLE-7).
    "sign_in_by_email": {Role.OWNER},
    # Floor has no Sign out: nobody on the floor could sign back in alone (SIGN-65).
    # The menu's row and the sign-out page both ask it.
    "sign_out": {Role.OWNER, Role.OFFICE},
    # Logins and devices (SIGN-62): the page, New code, and Remove.
    "see_logins": {Role.OWNER},
    "link_device": {Role.OWNER},
    "remove_device": {Role.OWNER},
}
