"""Real and equivalent lengths of the edges of the navigation graph (`piirrite:hasLength`,
`piirrite:hasEquivalentLength`), in metres. The ontology leaves the computation to its user: this is the one of this KG.

The real length is the distance covered. The equivalent length is the length of flat ground that takes as long to
cover, after the "equivalent walking distance" of Olszewski and Wibowo (2005, Transportation Research Record 1927),
which converts steps and crossings into metres. They differ only on staircases and elevators:
  - staircase: STAIR_COEFFICIENT × number of steps × STEP_GOING. Number of steps: the one given by the source,
    otherwise STEPS_PER_STOREY per storey climbed, otherwise DEFAULT_STEPS;
  - elevator: WALKING_SPEED × duration of the ride, i.e. what does not depend on the storeys (wait, doors, boarding,
    acceleration) plus the travel at constant speed. An elevator has one edge per pair of levels it serves, so that a
    ride is a single edge and its wait is counted once.
A connection between two levels is not drawn in plan: its real length is the going of its steps, or the height
climbed. An equivalent length is never shorter than the real one, nor a real length than the line in plan (the
router relies on it: a path is never shorter than the straight line between its ends).

Sources of the values:
  - STAIR_COEFFICIENT: inverse of the ratio between the speed on stairs (horizontal component) and on flat ground,
    from the regressions of Fujiyama and Tyler ("Free walking speeds on stairs", PED 2010, figures 3 and 4) for the
    slope of the step below (29.7°): 2.14 and 1.84 (young people, up and down), 2.12 and 1.94 (elderly people);
    mean 2.01;
  - STEP_RISE, STEP_GOING: limits of the French accessibility rules for new public buildings (order of 20 April 2017:
    rise of at most 16 cm, going of at least 28 cm);
  - STOREY_HEIGHT: distance between floors in the examples of Klote et al. (NISTIR 4730, 1992);
  - ELEVATOR_WAIT: target of the average waiting time in office buildings (25 s, designingbuildings.co.uk, "Lifts for
    office buildings");
  - DOOR_TIME (opening and closing, 900 mm centre-opening doors), BOARDING_TIME (time the doors stay open), CAR_SPEED
    and CAR_ACCELERATION (the lowest of the usual ranges for offices), LEVELLING_TIME: NISTIR 4730, table 1, sections
    4.1 and 4.2;
  - WALKING_SPEED: 1.1 m/s (3.5 ft/s), recommended for the general population at pedestrian crossings (TCRP report 112 /
    NCHRP report 562, 2006); cautious next to the 1.35 m/s of the participants of Fujiyama and Tyler. It turns a
    duration into metres: a route planner that uses the same speed gets the duration back;
  - DEFAULT_STEPS: median of the staircases of the campus whose number of steps is known (86 ways).
Check of the elevators: from the totals of Shah et al. ("Elevators or stairs?", CMAJ 2011), a trip of 3.4 storeys on
average lasts 84 s or 105 s in a busy hospital, wait included; the values above give 51 s.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

STEP_RISE = 0.16                    # metres
STEP_GOING = 0.28                   # metres
STAIR_COEFFICIENT = 2.0
DEFAULT_STEPS = 8
STOREY_HEIGHT = 3.2                 # metres
STEPS_PER_STOREY = round(STOREY_HEIGHT / STEP_RISE)
WALKING_SPEED = 1.1                 # metres per second
ELEVATOR_WAIT = 25.0                # seconds
DOOR_TIME = 5.9                     # seconds
BOARDING_TIME = 4.0                 # seconds
LEVELLING_TIME = 0.5                # seconds
CAR_SPEED = 1.0                     # metres per second
CAR_ACCELERATION = 0.6              # metres per second squared

CENTIMETRE = Decimal('0.01')


@dataclass(frozen=True)
class Lengths:
    real: float
    equivalent: float

    def rounded(self) -> tuple[Decimal, Decimal]:
        """To the centimetre; a positive length never becomes zero (an entrance may lie 8 mm away from its path)."""
        return tuple(max(CENTIMETRE, Decimal(str(x)).quantize(CENTIMETRE)) if x > 0 else Decimal(0)
                     for x in (self.real, self.equivalent))


def flat(plan: float) -> Lengths:
    return Lengths(plan, plan)


def staircase(plan: float, storeys: float = 0, steps: float | None = None) -> Lengths:
    """`plan`: length of the line; `storeys`: levels climbed (0: unknown, the staircase is then drawn in plan);
    `steps`: number of steps, if known (a share of it for a piece of a staircase)."""
    if steps is None:
        steps = storeys * STEPS_PER_STOREY if storeys else DEFAULT_STEPS
    going = steps * STEP_GOING
    real = max(plan, going) if storeys else plan
    return Lengths(real, max(real, STAIR_COEFFICIENT * going))


def ride_duration(height: float) -> float:
    """Seconds from the call of an elevator to its doors open on arrival (`height`: metres climbed or descended)."""
    boarding = ELEVATOR_WAIT + BOARDING_TIME + DOOR_TIME
    ramp = CAR_SPEED ** 2 / CAR_ACCELERATION       # distance to reach the constant speed, then to stop
    travel = (height / CAR_SPEED + CAR_SPEED / CAR_ACCELERATION if height >= ramp
              else 2 * (height / CAR_ACCELERATION) ** 0.5)
    return boarding + travel + LEVELLING_TIME + DOOR_TIME / 2


def elevator(plan: float, storeys: float) -> Lengths:
    height = storeys * STOREY_HEIGHT
    real = max(plan, height)
    return Lengths(real, max(real, WALKING_SPEED * ride_duration(height)))
