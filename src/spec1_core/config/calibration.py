# @domain:   spec-1
# @module:   config_calibration
# @loc:      gh_main
# @status:   stable
# @depends:  NONE

"""SPEC-1 Calibration Parameters.

Operational parameters — not published. Changes require operator sign-off.
"""

from __future__ import annotations

SOURCE_CREDIBILITY: dict[str, float] = {
    "war_on_the_rocks": 0.85,
    "cipher_brief":     0.88,
    "lawfare":          0.87,
    "rand":             0.90,
    "just_security":    0.85,
    "atlantic_council": 0.82,
    "defense_one":      0.83,
    "38_north":         0.89,
    "nk_news":          0.85,
    "csis_korea":       0.88,
    "yonhap":           0.82,
    "reuters_world":    0.90,
    "reuters_us":       0.90,
    "ap_top":           0.88,
    "propublica":       0.85,
    "politico":         0.78,
    # Think tanks and policy research
    "bellingcat": 0.88,
    "crisis_group": 0.88,
    "rusi": 0.87,
    "chatham_house": 0.87,
    "ecfr": 0.82,
    "aspi_strategist": 0.82,
    "lowy_interpreter": 0.82,
    "arms_control_association": 0.85,
    "stimson": 0.83,
    "small_wars_journal": 0.78,
    # Defense press
    "breaking_defense": 0.83,
    "defense_news": 0.83,
    "usni_news": 0.87,
    "long_war_journal": 0.83,
    "military_times": 0.80,
    "task_and_purpose": 0.78,
    # World affairs and world news
    "foreign_policy": 0.83,
    "the_diplomat": 0.80,
    "bbc_world": 0.87,
    "guardian_world": 0.80,
    "npr_world": 0.85,
    "dw": 0.82,
    "france24": 0.80,
    "rferl": 0.80,
    "meduza": 0.80,
    "kyiv_independent": 0.78,
    "daily_nk": 0.75,
    # US politics, courts and accountability
    "npr_politics": 0.85,
    "roll_call": 0.83,
    "scotusblog": 0.88,
    "courthouse_news": 0.83,
    "occrp": 0.88,
    "icij": 0.88,
    "the_intercept": 0.75,
    # Official sources: authentic releases, but each speaks for itself
    "us_doj": 0.80,
    "us_state_department": 0.75,
    "us_defense_department": 0.75,
    "gao": 0.90,
    "cisa": 0.88,
    "un_news": 0.80,
    # Cyber and influence operations
    "krebs_on_security": 0.87,
    "the_record": 0.83,
    "cyberscoop": 0.83,
    "citizen_lab": 0.88,
    "dfrlab": 0.83,
    "euvsdisinfo": 0.75,
    # Oregon and the states
    "opb": 0.85,
    "oregon_capital_chronicle": 0.83,
    "stateline": 0.83,
}

DEFAULT_CREDIBILITY:    float = 0.60
CREDIBILITY_THRESHOLD:  float = 0.65   # above DEFAULT_CREDIBILITY: unlisted sources are blocked
VOLUME_THRESHOLD:       float = 0.30
VELOCITY_THRESHOLD:     float = 0.50   # 0.50 = published within 72h (was 0.0: never blocked)
NOVELTY_THRESHOLD:      int   = 1
ARCHIVE_THRESHOLD:      float = 0.40
PRIORITY_ELEVATED:      float = 0.75
PRIORITY_STANDARD:      float = 0.55
DEFAULT_ANALYST_WEIGHT: float = 0.60

VOLUME_TIERS: list[tuple[int, float]] = [
    (500, 1.0),
    (200, 0.75),
    (80,  0.50),
    (30,  0.30),
    (0,   0.10),
]

COMPOSITE_WEIGHTS: dict[str, float] = {
    "credibility": 0.30,
    "volume":      0.20,
    "velocity":    0.20,
    "novelty":     0.30,
}

CLASSIFICATION_WEIGHTS: dict[str, float] = {
    "CORROBORATED": 1.0,
    "ESCALATE":     0.85,
    "INVESTIGATE":  0.70,
    "MONITOR":      0.55,
    "CONFLICTED":   0.35,
    "ARCHIVE":      0.15,
}

ANALYST_WEIGHTS: dict[str, float] = {
    "Julian E. Barnes":  0.90,
    "Ken Dilanian":      0.85,
    "Natasha Bertrand":  0.87,
    "Shane Harris":      0.88,
    "Phillips O'Brien":  0.85,
    "Michael Kofman":    0.92,
    "Dara Massicot":     0.91,
    "Thomas Rid":        0.89,
    "Melinda Haring":    0.86,
}

CONFIDENCE_BLEND: dict[str, float] = {
    "outcome_confidence":    0.50,
    "source_weight":         0.25,
    "analyst_weight":        0.15,
    "classification_weight": 0.10,
}

# Feed text kept on each stored record, and all the brief ever sees of an item.
SIGNAL_EXCERPT_CHARS: int = 600
