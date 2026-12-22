"""Reads for vehicles: rules that read data, never change it (ADR-0005)."""

from apps.core.text import tidy_name
from apps.vehicles.models import Car, CarBrand


def car_brand_named(workshop, typed):
    """The brand on the workshop's list that these words name, whatever the capitals; None when
    the list has none (JOB-17)."""
    return CarBrand.objects.for_workshop(workshop).filter(name__iexact=tidy_name(typed)).first()


def _car_with(workshop, box, value, besides):
    # No value names no car: a car can be left with no plate for a while (KNOWN-3), and many
    # have no VIN.
    if not value:
        return None
    cars = (
        Car.objects.for_workshop(workshop).filter(**{box: value}).select_related("car_model__brand")
    )
    if besides is not None:
        cars = cars.exclude(pk=besides.pk)
    return cars.first()


def car_with_plate(workshop, plate, *, besides=None):
    """The car other than `besides` that has this tidied plate today; None when no car has."""
    return _car_with(workshop, "plate", plate, besides)


def car_with_vin(workshop, vin, *, besides=None):
    """The car other than `besides` that has this tidied VIN; None when no car has."""
    return _car_with(workshop, "vin", vin, besides)


def cars_by_key(workshop, keys):
    """The workshop's cars with these keys, each by its key, with its brand and model."""
    cars = Car.objects.for_workshop(workshop).filter(pk__in=keys)
    return {car.pk: car for car in cars.select_related("car_model__brand")}


#: A customer's own chat on WhatsApp, opened empty (PRINT-9).
WHATSAPP_CHAT = "https://wa.me/91{digits}"


def whatsapp_chat_url(number):
    """The address that opens this customer's own WhatsApp chat, empty; "" when the number
    cannot honestly be read as an Indian mobile (PRINT-9, v1's whatsapp_chat_url).

    Every character but a digit is dropped. Then 12 digits starting 91 lose the 91, and 11
    starting 0 lose the 0, and what is left must be 10 digits starting 6, 7, 8 or 9, as every
    Indian mobile does and a landline does not. Anything else opens no chat, never a guess: a
    wrong guess would send a customer's bill to a stranger. Here, beside the customer, so the
    car's page can use it too (Car profiles).
    """
    digits = "".join(char for char in str(number or "") if char in "0123456789")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        return ""
    return WHATSAPP_CHAT.format(digits=digits)
