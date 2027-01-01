"""The ready lists of jobs and of concerns, one of each for every workshop (docs/rules/names.md,
NAME-15, NAME-16, NAME-18).

Most jobs are a part's name with what is done to it, so they are made from the ready list of parts
(apps/inventory/ready_parts.py), and a part added there has its job at once: Oil filter gives Oil
filter replacement. Each name is the name of the work, never what was done, because a job card
shows it before the work and the bill after it (JOB-34). A line is written as on that list, in the
order it is offered in, the usual ones first.
"""

from dataclasses import replace

from apps.core.ready_names import CORNERS, ENDS, HANDS, SIDE_WORDS, ReadyList, ready
from apps.inventory.known_words import PLAIN_WORDS
from apps.inventory.ready_parts import OTHER_PARTS, READY_PARTS, USUAL_PARTS

# ---------------------------------------------------------------------------------------
# What is done to a part (NAME-18)
# ---------------------------------------------------------------------------------------

#: Every part that is not used up has this one, and the other words people type for it.
REPLACEMENT = ("replacement", "replaced replace replacing change changed changing new")

#: The parts that are cleaned too.
CLEANING = ("cleaning", "cleaned clean")
CLEANED = (
    "Air filter",
    "Cabin filter",
    "Spark plug",
    "Brake pad",
    "Brake caliper",
    "Brake drum",
    "ABS sensor",
    "Fuel injector",
    "Fuel tank",
    "Throttle body",
    "Intake manifold",
    "Mass air flow sensor",
    "MAP sensor",
    "Intercooler",
    "Turbocharger",
    "EGR valve",
    "EGR cooler",
    "DPF",
    "Catalytic converter",
    "PCV valve",
    "Oil pan",
    "Transfer case",
    "Radiator",
    "Expansion tank",
    "AC condenser",
    "AC evaporator",
    "AC blower motor",
    "AC vent",
    "Battery terminal",
    "Electrical connector",
    "Sunroof drain pipe",
    "Windshield washer tank",
    "Windshield washer nozzle",
    "Seat",
    "Carpet",
    "Roof lining",
)

#: The parts that are mended too.
REPAIR = ("repair", "repaired repairing fix fixed")
REPAIRED = (
    "AC compressor",
    "AC hose",
    "AC control panel",
    "Radiator",
    "Radiator fan",
    "Alternator",
    "Starter motor",
    "Steering rack",
    "Power steering pump",
    "Brake caliper",
    "ABS module",
    "Parking brake motor",
    "Air strut",
    "Air suspension compressor",
    "Air suspension valve block",
    "Transmission",
    "Mechatronic unit",
    "Transmission control module",
    "Transfer case",
    "Transfer case motor",
    "Differential",
    "Propeller shaft",
    "Drive shaft",
    "Engine",
    "Cylinder head",
    "Turbocharger",
    "Exhaust pipe",
    "Silencer",
    "Fuel injector",
    "Fuel tank",
    "Engine control unit",
    "Body control module",
    "Airbag module",
    "Instrument cluster",
    "Infotainment screen",
    "Head unit",
    "Wiring harness",
    "Key",
    "Horn",
    "Headlight",
    "Tail light",
    "Window regulator",
    "Door lock",
    "Door handle",
    "Side mirror",
    "Seat",
    "Seat motor",
    "Sunroof motor",
    "Sunroof glass",
    "Wiper motor",
    "Alloy wheel",
    "Bumper",
    "Bonnet",
    "Fender",
    "Door",
    "Boot lid",
    "Windshield",
    "Roof lining",
    "Dashboard",
)

#: The parts that are taken out and put back for other work.
REFITTING = (
    "removal and installation",
    "removed remove removing installed install installing refit refitted refitting fitted fitting",
)
REFITTED = (
    "Engine",
    "Transmission",
    "Exhaust pipe",
    "Silencer",
    "Dashboard",
    "Bumper",
    "Headlight",
    "Seat",
    "Door trim",
    "Center console",
    "Roof lining",
    "Windshield",
    "Sunroof glass",
    "Fuel tank",
    "Fuel injector",
    "Intake manifold",
    "Exhaust manifold",
    "Turbocharger",
    "Cylinder head",
    "Oil pan",
    "Radiator",
    "AC compressor",
    "AC evaporator",
    "Steering rack",
    "Subframe",
    "Differential",
    "Transfer case",
    "Propeller shaft",
    "Drive shaft",
    "Flywheel",
    "Starter motor",
    "Alternator",
    "Instrument cluster",
    "Engine under cover",
    "Fender liner",
)


def _done_to(parts, work):
    """Each of these parts as a job, with what is done to it."""
    name, other_words = work
    return [replace(part, work=name, work_words=other_words) for part in parts]


def _named(*names):
    """The parts with these names, in the order they are written here."""
    parts = {part.name: part for part in READY_PARTS.names}
    return [parts[name] for name in names]


# ---------------------------------------------------------------------------------------
# The jobs that are not about one part
# ---------------------------------------------------------------------------------------

#: What most workshops do every week.
USUAL_JOBS = (
    ready("Periodic service", "general service", "full service", "regular service", "car service"),
    ready("Wheel alignment", "3D alignment", "camber adjustment"),
    ready("Wheel balancing"),
    ready("Computer diagnosis", "scanning", "scanner check", "OBD scan", "fault scan"),
    ready("General inspection", "full check-up", "vehicle inspection", "general checking"),
    ready("AC gas refill", "AC gas charging", "AC gas filling", "AC recharge"),
    ready("AC service"),
)

OTHER_JOBS = (
    ready("AC leak test", "AC gas leak check"),
    ready("Service light reset", "service reset", "oil service reset"),
    ready("Fault code clearing", "error code clearing", "check light reset"),
    ready("Battery charging"),
    ready("Battery registration", "battery coding"),
    ready("Tyre rotation", "tire rotation"),
    ready("Tyre puncture repair", "tire puncture repair"),
    ready("Brake bleeding", "brake air bleeding"),
    ready("Brake service", "brake overhaul"),
    ready("Brake disc turning", "brake disc skimming", "disc resurfacing", sides=ENDS),
    ready("Parking brake adjustment", "handbrake adjustment"),
    ready("Coolant top-up", "coolant refill"),
    ready("Engine oil top-up"),
    ready("Brake fluid top-up"),
    ready("AdBlue top-up", "AdBlue refill", "DEF refill"),
    ready("Cooling system flushing", "radiator flushing", "coolant flushing"),
    ready("Cooling system pressure test"),
    ready("Oil leak repair", "oil leakage repair"),
    ready("Coolant leak repair", "water leakage repair"),
    ready("Engine flushing"),
    ready("Engine decarbonising", "carbon cleaning"),
    ready("Engine tuning", "tune-up"),
    ready("Engine overhaul", "engine rebuild", "engine reconditioning"),
    ready("Engine compression test"),
    ready("Cylinder head overhaul", "cylinder head reconditioning", "cylinder head facing"),
    ready("Tappet adjustment", "valve clearance adjustment"),
    ready("Turbocharger overhaul", "turbocharger reconditioning"),
    ready("Transmission overhaul", "gearbox overhaul", "gearbox rebuild"),
    ready("Transmission adaptation", "gearbox adaptation"),
    ready("Clutch overhaul"),
    ready("Steering rack overhaul", "steering rack reconditioning"),
    ready("Suspension overhaul", "suspension work"),
    ready("Suspension check", "suspension inspection", sides=ENDS),
    ready("Air suspension calibration", "ride height calibration"),
    ready("Steering angle sensor calibration", "steering angle reset"),
    ready("Throttle body adaptation", "throttle reset"),
    ready("Injector coding"),
    ready("DPF regeneration"),
    ready("Fuel pressure test"),
    ready("Smoke test", "vacuum leak test"),
    ready("Module programming", "ECU programming", "module coding", "ECU flashing"),
    ready("Software update"),
    ready("Key programming", "key coding", "duplicate key"),
    ready("Airbag light reset"),
    ready("Wiring repair", "wiring diagnosis and repair", "wiring work", "wiring check"),
    ready("Electrical fault finding", "electrical check", "electrical work"),
    ready("Fuel gauge repair"),
    ready("Parking sensor check"),
    ready("Camera calibration"),
    ready("Headlight adjustment", "headlight alignment", "headlight focusing", sides=HANDS),
    ready("Headlight polishing", "headlight restoration", sides=HANDS),
    ready("Noise check", "rattle check", "abnormal noise check"),
    ready("Water leak check"),
    ready("Sunroof service", "sunroof lubrication"),
    ready("Door alignment", "door adjustment", sides=CORNERS),
    ready("Hinge lubrication", "door greasing"),
    ready("Denting and painting", "tinkering and painting", "body work", "patch work"),
    ready("Dent repair", "dent removal", sides=CORNERS),
    ready("Bumper painting", sides=ENDS),
    ready("Door painting", sides=CORNERS),
    ready("Fender painting", sides=HANDS),
    ready("Bonnet painting"),
    ready("Full body painting"),
    ready("Alloy wheel painting", "alloy wheel refurbishing"),
    ready("Body polishing", "rubbing and polishing", "buffing"),
    ready("Ceramic coating"),
    ready("Underbody coating", "anti-rust coating"),
    ready("Body wash", "car wash", "water service"),
    ready("Engine bay cleaning", "engine room cleaning"),
    ready("Interior cleaning", "interior detailing", "vacuum cleaning"),
    ready("Window film removal", "sun film removal"),
    ready("Rat repellent treatment", "rodent treatment"),
    ready("Accessory fitting", "accessories installation"),
    ready("Test drive", "road test"),
    ready("Pre-purchase inspection", "used car inspection"),
    ready("Towing", "recovery", "breakdown pick-up"),
    ready("Pick-up and drop"),
)

READY_JOBS = ReadyList(
    [*_done_to(USUAL_PARTS, REPLACEMENT), *USUAL_JOBS],
    [
        *OTHER_JOBS,
        *_done_to(OTHER_PARTS, REPLACEMENT),
        *_done_to(_named(*CLEANED), CLEANING),
        *_done_to(_named(*REPAIRED), REPAIR),
        *_done_to(_named(*REFITTED), REFITTING),
    ],
)

# ---------------------------------------------------------------------------------------
# What is wrong with a car (JOB-33)
# ---------------------------------------------------------------------------------------

#: What most cars come in for.
USUAL_CONCERNS = (
    ready("Periodic service due", "general service", "regular service"),
    ready("Engine check light on", "check engine light on", "engine warning light"),
    ready("AC not cooling", "low cooling"),
    ready("Engine oil leak", "oil leakage"),
    ready("Coolant leak", "water leakage"),
    ready("Engine overheating", "high temperature"),
    ready("Brake noise", "brake squeaking", sides=ENDS),
    ready("Suspension noise", "noise on bumps", sides=CORNERS),
    ready("Starting trouble", "not starting", "hard starting"),
    ready("Battery weak", "battery drain", "battery discharging"),
    ready("Low pickup", "no power", "low power", "power loss"),
    ready("Steering vibration", "vibration at high speed", "wobbling"),
    ready("Vehicle pulling to one side", "pulling to left", "pulling to right"),
)

OTHER_CONCERNS = (
    # The engine
    ready("Engine noise", "abnormal engine noise", "tappet noise"),
    ready("Engine vibration"),
    ready("Engine misfiring", "missing"),
    ready("Engine stalling", "engine cuts off while driving"),
    ready("Rough idling", "unstable RPM", "idling problem"),
    ready("Engine oil level low", "oil consumption high"),
    ready("Engine oil pressure warning"),
    ready("Coolant level low", "coolant warning"),
    ready("Black smoke"),
    ready("White smoke"),
    ready("Blue smoke"),
    ready("Low mileage", "high fuel consumption", "poor fuel average"),
    ready("Fuel smell", "diesel smell", "petrol smell"),
    ready("Fuel leak", "diesel leakage", "petrol leakage"),
    ready("Burning smell"),
    ready("Exhaust noise", "silencer noise"),
    ready("Exhaust smoke smell"),
    ready("Turbo noise", "whistling noise"),
    ready("Belt noise", "belt squealing"),
    ready("DPF warning light", "DPF full"),
    ready("AdBlue warning", "DEF warning"),
    ready("Engine timing noise", "timing chain noise"),
    ready("Engine in limp mode", "reduced power"),
    # Gears and wheels
    ready("Gear shifting jerk", "transmission jerk", "gearbox jerking"),
    ready("Gear not shifting", "gear slipping", "gear hard"),
    ready("Transmission warning light", "gearbox warning"),
    ready("Transmission oil leak", "gearbox oil leakage"),
    ready("Transmission noise", "gearbox noise"),
    ready("Differential noise", sides=ENDS),
    ready("Clutch slipping"),
    ready("Clutch hard", "clutch pedal hard"),
    ready("Wheel bearing noise", "humming noise", sides=CORNERS),
    ready("Wheel vibration", sides=CORNERS),
    ready("Tyre wearing unevenly", "tire wear", sides=CORNERS),
    ready("Tyre pressure warning", "tire pressure warning", "TPMS warning"),
    ready("Tyre puncture", "flat tyre", "air leaking", sides=CORNERS),
    ready("Propeller shaft noise"),
    ready("Axle noise", "drive shaft noise", sides=CORNERS),
    # Steering, suspension and brakes
    ready("Steering hard", "steering tight", "heavy steering"),
    ready("Steering noise"),
    ready("Steering play", "steering loose"),
    ready("Steering wheel not straight", "steering off center"),
    ready("Steering warning light"),
    ready("Power steering oil leak"),
    ready("Shock absorber leak", "shock absorber weak", sides=CORNERS),
    ready("Air suspension low", "air suspension leak", "vehicle sitting low", sides=CORNERS),
    ready("Air suspension warning"),
    ready("Brake vibration", "brake judder"),
    ready("Brake weak", "low braking", "brake not holding"),
    ready("Brake pedal hard", "brake pedal spongy"),
    ready("Brake warning light", "brake pad warning"),
    ready("Brake jam", "brake sticking", sides=CORNERS),
    ready("ABS warning light"),
    ready("Parking brake not working", "handbrake not working"),
    # Air conditioning
    ready("AC noise", "blower noise", "compressor noise"),
    ready("AC smell", "bad smell from AC"),
    ready("AC blower not working"),
    ready("AC water leak inside"),
    ready("Heater not working"),
    # Lights and the electric parts
    ready("Headlight not working", "headlight dim", sides=HANDS),
    ready("Tail light not working", "brake light not working", sides=HANDS),
    ready("Fog light not working", sides=CORNERS),
    ready("Indicator not working", sides=CORNERS),
    ready("Interior light not working"),
    ready("Water inside headlight", "headlight fogging", sides=HANDS),
    ready("Horn not working"),
    ready("Wiper not working", "wiper noise", sides=ENDS),
    ready("Washer not spraying"),
    ready("Window not working", "power window not working", sides=CORNERS),
    ready("Door lock not working", "central lock problem", sides=CORNERS),
    ready("Door not opening", sides=CORNERS),
    ready("Side mirror not working", sides=HANDS),
    ready("Sunroof not working", "sunroof not closing"),
    ready("Sunroof leak", "water leaking inside"),
    ready("Seat not moving", "seat adjustment not working", sides=HANDS),
    ready("Boot not opening", "dicky not opening", "tailgate not working"),
    ready("Key not detected", "remote key not working"),
    ready("Infotainment screen not working", "display not working", "touch not working"),
    ready("Speaker not working", "no sound", sides=CORNERS),
    ready("Reverse camera not working"),
    ready("Parking sensor not working", "parking sensor error", sides=ENDS),
    ready("Instrument cluster not working", "meter not working", "speedometer not working"),
    ready("Airbag warning light"),
    ready("Alternator not charging", "battery charging warning"),
    ready("Warning message on display", "many warning lights"),
    # The body
    ready("Dent and scratch", "body damage", sides=CORNERS),
    ready("Bumper damaged", "bumper loose", sides=ENDS),
    ready("Windshield crack", "windshield broken", sides=ENDS),
    ready("Under cover loose", "engine guard loose"),
    ready("Rattling noise from dashboard", "dashboard noise"),
    ready("Door noise", "wind noise", sides=CORNERS),
    ready("Rat damage", "rat bite", "wiring cut by rat"),
    # Asked for, with nothing wrong
    ready("Check before a long trip", "general check-up"),
    ready("Wheel alignment and balancing"),
    ready("Body wash and cleaning"),
)

READY_CONCERNS = ReadyList(USUAL_CONCERNS, OTHER_CONCERNS)

#: The words that no job is marked for (NAME-20).
WORDS_KNOWN = READY_PARTS.words | READY_JOBS.words | READY_CONCERNS.words | PLAIN_WORDS | SIDE_WORDS
