"""The words that people put beside a part's or a job's name, which are on no ready list and no slip
either (docs/rules/names.md, NAME-20). The mark Check spelling stands on a name with a word that is
neither here nor on a ready list, so a good word that gets the mark is added here.

A word stands once, in its plain form: leak is also leaks, leaked and leaking (words_not_known). The
forms that do not follow that, like fitted, stand beside it. Never add a word that people type by
mistake for another: break is not here, because break pad is the slip the mark is for.
"""

from apps.core.ready_names import words_of

#: The small words, and what says which one it is.
SMALL_WORDS = """
    a about above after again all along already also always and any as at away back before below
    between both but by daily don down due during each even every few for fr from full fully gone
    had half has have if in into is it its later less many maybe monday month more most near never
    new next no not of off often ok old on once one only or other out over own per same second
    side so sometimes soon still than that the them then there they this three through till to
    together tomorrow too twice two under until up week when while with within without yes
    yesterday
"""

#: How a thing is, or what was found.
STATES = """
    abnormal aligned alternate automatic available bad bald bent big blocked blown bottomed
    brittle broken burnt cheap choked clean clear cold common complete contaminated correct
    cracked dark dead deep defective dim dirty discharged discoloured double draggy dry dull easy
    empty erratic excess external extra faulty fine first fitted flat free frequent frothy genuine
    good great hard healthy heavy high hot idle illuminated imported incomplete indian
    intermittent internal irregular jerky large last late lazy leaky lean leftover light local
    long loose lost low main manual medium milky minor misaligned missing moist narrow noisy
    normal okay open original own partial pending perished poor proper quick random ready rough
    rusty safe second seized semi separate severe sharp short shorted similar single slow small
    smooth snapped soft sound special spongy stable standard stiff strong stuck sudden swollen
    synthetic temporary thick thin tight total uneven unknown unstable unusual upper urgent used
    visible weak wet whole wide worn wrong
"""

#: What is done, in the plain form.
WORK = """
    accelerate activate add adjust advise align apply approve arrange arrest ask assemble attach
    backfire balance beat bend bleed blend blister block boil bore bounce bring bubble burst buzz
    bypass calibrate calibration call carry change charge chatter check chip clean clear click
    close coat code collect combust communicate compress confirm connect contaminate convert
    correct corrode couple cover crack crank crimp cut cutting damage decal decarbonise
    decarbonize degrease deliver dent detach detect diagnose diagnosis disassemble disconnect
    dismantle do done drain dress drift drill drip dripped dripping drive droop dry earth empty
    erase examine extend fabricate fabrication fade fail fasten fault feed fill find finish fit
    fitted fitting fix flash flicker flush fold found freeze glue grease grind grinding grip
    ground hang heat hesitate hesitation hiss hold hone hum illuminate improve inflate initialise
    initialize insert inspect inspection install installation insulate investigate jam jammed
    jamming join judder jump keep knock lap lapped lapping lathe leak leakage level lift load lock
    loosen lubricate lubrication machine made maintain make mask match measure melt misfire mix
    modification modified modify monitor mount move need observe ooze open operate order overfill
    overflow overhaul overheat overtighten paint pair park patch peel perish ping plan polish pour
    prepare press prime program programme programmed programming protect pull pump punch puncture
    push rattle reach read reassemble rebuild rebuilt recalibrate recalibration recharge reclaim
    recommend recondition recover rectification rectified rectify redo redone reduce refill refit
    refitted refitting refresh refurbish regenerate reinforce relearn relocate remove renew
    repaint repair repeat replace request reset restore resurface return rev reverse rewind rewire
    rinse rotate rub rubbed rubbing run running rust sag sand scan scanned scanning scrape scratch
    scrub seal secure seep seepage seize send separate service set setting shake sharpen shear
    shift shorten show shudder shut skim skimmed skimming slide slip slipped slipping soak solder
    sort spill spin splice split sponginess spray squeak squeal stall start steam stick stitch
    stop stopped stopping straighten strain strip stripped stripping suggest supplied supply surge
    suspect swap swapped sweep swell switch synchronise take tap tapped tapping teach tear tension
    test thread tie tighten tilt tint top topped topping touch tow trace track travel treat
    tremble trigger trim trimmed trimming try tune turn twist underfill unlock update upgrade use
    vacuum verify vibrate wander warm wash waste wear weld wind wipe wobble wobbling wrap wrapped
    wrapping
"""

#: The things named beside a part.
THINGS = """
    accessory accident adapter adaptor additive adhesive age alarm aluminium anchor angle approval
    apr april area arm armature armrest ashtray assembly assly assy aug august bag ball band bar
    barrel base battery beading beam bed bezel bit black block blue bluetooth board body bond
    booster bottle bottom box brace bracket brass bridge brown brush buffer bumper bundle bus
    button cabin cage camera can cap car carbon card case casing catch cavity cement center centre
    chamber channel chassis child chrome cigarette circuit claim cleanliness clearance cloth
    clutch cng coating coil collar color colour column combination compartment complaint component
    compound compression computer condensation condition cone connection console contact container
    continuity control controller cooler copper cord core corner corrosion counter couple coupler
    coupling crown cup current curtain cushion customer dash data date day dec december deck
    defect deflector demister deposit design detail diagram dial diff dirt distance door driver
    drum duct dust dynamo edge electrical electrician electronic element emergency emission end
    entry error estimate evidence extension exterior eye fabric face factory feb february felt
    fiber fibre filler film finger firmware fitment flange flap floor foam foil foot fork frame
    freezer friday frost fumes function gap garage garnish gas gloss gold grade gray grease green
    grey grill grip groove guard guide gum hand handle harness head heater height highway holder
    hole home hook hour humidity hydraulic ice ignition immobiliser immobilizer impact inch
    information inlet inside inspection insulation intake interior interval iron issue item jack
    jacket jan january jerk job journal jul july jun junction june kg kick kid kilometre kit km
    knob labour lace lacquer lamp layer lead leather led leftover leg lens lever lid life lighter
    limit line lining lip liquid liter litre loom lpg ltr lubricant machine magnet maintenance map
    mar march mark masking master mat material matte may mechanism member memory message metal
    mileage mirror missing mode model moisture monday motion mould mouth mud navigation neck
    needle net network no noise nos nov november number nylon oct october odometer odour oe oem
    office opening option outlet output overspray owner oxygen pack packet packing pad pair panel
    paper parking part partition passenger paste path pattern pcs pedal picture piece pillar pit
    pivot plastic plate play pocket point port position power price primer problem process product
    profile projector protection protector putty quality quantity quarter ramp range rate ratio
    rattle reading reason receiver recirculation record red reference remote report request
    reserve residue resistance resistor result ribbon ride rim ring riser rivet road roadside rod
    roller room rope round routine row rubber runner safety sample sanding saturday scale season
    section seepage segment seizure sensor sep sept september sequence serial series shade shape
    sheet shield shim shop sign signal silver size skin sleeve slider slot sludge smell smoke
    socket software solution sound source space spacer spare speed spline sponge spool spot square
    stage stain stand star station stay steel step sticker stock storage strainer strap straps
    stroke structure stud style suction sunday support surface suspension symbol synth synthetic
    system tab table tail tape tappet target temperature tension terminal thermostat throttle
    thursday time timer tip tool toolkit tools torque tower transparent transponder tray treatment
    trial trip trouble tube tuesday tunnel turbine type undercoat unit upholstery vapour vehicle
    vent version view vinyl voltage volume wall warning warranty wash water weather wednesday
    weight well whistle white width winding windscreen windshield wing wire wood wool workshop
    wrench year yellow yoke zone
"""

#: The makers that a part is often named with, the cars' own among them.
MAKERS = """
    Akebono Arnott ATE Bilstein Bosch Brembo Eibach Febi Ferodo Gabriel Jurid Koni KYB Lemforder
    Meyle Monroe Moog Pagid Sachs Textar TRW Wabco Zimmermann
    Filtron Hengst Knecht Mahle Mann Purolator Wix
    Amsoil Castrol Edge Elf Fuchs Gulf Helix Liqui Magnatec Mobil Moly Motul Petronas Ravenol Servo
    Shell Valvoline Veedol
    Amaron Exide Luminous SF Sonic Varta
    Apollo Bridgestone Ceat Continental Dunlop Goodyear Hankook JK Michelin MRF Pirelli Yokohama
    Beru Champion Delphi Denso Hella Magneti Marelli NGK Osram Philips Pierburg Siemens Valeo VDO
    Contitech Dayco FAG Gates INA Koyo LuK NSK NTN SKF SNR Timken
    Ajusa Behr BorgWarner Corteco Elring Garrett Holset Nissens Reinz Victor
    Loctite Permatex Threebond Wurth
    Audi Bentley Benz BMW Chevrolet Citroen Datsun Fiat Ford Honda Hyundai Isuzu Jaguar Jeep Kia
    Lamborghini Land Lexus Mahindra Maruti Maserati Mercedes Mini Mitsubishi Nissan Opel Peugeot
    Porsche Renault Rolls Rover Royce Skoda Suzuki Tata Tesla Toyota Volkswagen Volvo VW
"""

PLAIN_WORDS = words_of([SMALL_WORDS, STATES, WORK, THINGS, MAKERS])
