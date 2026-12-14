"""Real and equivalent lengths of the edges of the navigation graph (`piirrite:hasLength`,
`piirrite:hasEquivalentLength`), in metres. The ontology leaves the computation to its user: this is the one of this KG.

The real length is the distance covered. The equivalent length is the length of flat ground that takes as long to
cover, after the "equivalent walking distance" of Olszewski and Wibowo (2005, Transportation Research Record 1927),
which converts steps and crossings into metres. They differ only on staircases and elevators:
  - staircase: STAIR_COEFFICIENT × number of steps × STEP_GOING. Number of steps: the one given by the source,
    otherwise STEPS_PER_STOREY per storey climbed, otherwise DEFAULT_STEPS;
  - elevator: ELEVATOR_COEFFICIENT × storeys climbed × STOREY_HEIGHT. The wait is not counted: an elevator is one
    edge per storey, so that a trip over several storeys would count it several times.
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
  - ELEVATOR_COEFFICIENT: speed on flat ground (1.35 m/s, mean of the 33 participants of Fujiyama and Tyler, table 4)
    over the speed of the car (1 m/s, the lowest of the usual range for offices in NISTIR 4730);
  - DEFAULT_STEPS: median of the staircases of the campus whose number of steps is known (86 ways).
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
ELEVATOR_COEFFICIENT = 1.35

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


def elevator(plan: float, storeys: float) -> Lengths:
    height = storeys * STOREY_HEIGHT
    real = max(plan, height)
    return Lengths(real, max(real, ELEVATOR_COEFFICIENT * height))
