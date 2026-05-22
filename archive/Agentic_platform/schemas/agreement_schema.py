"""
schemas/agreement_schema.py
────────────────────────────
Pydantic data models for the structured credit agreement JSON.
Every field that agents will consume is defined and typed here.
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Literal
from enum import Enum


# ── Enums ─────────────────────────────────────────────────────────────────────

class ThresholdOperator(str, Enum):
    LTE = "less_than_or_equal"
    GTE = "greater_than_or_equal"
    LT  = "less_than"
    GT  = "greater_than"
    EQ  = "equal"

class CovenantType(str, Enum):
    LEVERAGE_RATIO      = "leverage_ratio"
    INTEREST_COVERAGE   = "interest_coverage"
    ASSET_COVERAGE      = "asset_coverage"
    LIQUIDITY           = "liquidity"
    CASH_BALANCE        = "cash_balance"
    RESTRICTED_PAYMENTS = "restricted_payments"
    INDEBTEDNESS_CAP    = "indebtedness_cap"
    OTHER               = "other"

class TriggerMetric(str, Enum):
    LEVERAGE_RATIO  = "leverage_ratio"
    BB_UTILIZATION  = "bb_utilization"


# ── Sub-models ────────────────────────────────────────────────────────────────

class CovenantThreshold(BaseModel):
    """A single threshold value for a covenant, tied to a specific period."""
    period:      str                               # e.g. "Borrowing Base Trigger Period"
    operator:    ThresholdOperator
    value:       float                             # e.g. 2.25 or 750000000
    unit:        str                               # "ratio" | "dollars" | "percent"
    consequence: Optional[str] = None             # what happens on breach


class Covenant(BaseModel):
    """One financial covenant from the credit agreement."""
    covenant_name:         str
    covenant_type:         CovenantType
    description:           str
    formula_numerator:     Optional[str] = None
    formula_denominator:   Optional[str] = None
    thresholds:            List[CovenantThreshold]
    measurement_frequency: str                    # e.g. "quarterly"
    measurement_date:      str                    # e.g. "last day of fiscal quarter"
    section_reference:     str                    # e.g. "Section 11.11(a)"
    cure_period_days:      Optional[int]  = None
    notes:                 Optional[str]  = None


class PricingTier(BaseModel):
    """One row in a pricing grid table."""
    table_number:       int                       # 1 or 2
    table_name:         str                       # e.g. "Leverage Ratio Grid"
    trigger_metric:     TriggerMetric
    condition:          str                       # e.g. ">= 3.00x"
    libor_spread_pct:   float                     # e.g. 2.25
    abr_spread_pct:     float                     # e.g. 1.25
    commitment_fee_pct: float                     # e.g. 0.50


class Party(BaseModel):
    """A party to the credit agreement."""
    role:             str
    name:             str
    additional_roles: List[str] = []


class KeyDefinition(BaseModel):
    """A defined term from the agreement."""
    term:              str
    definition:        str
    section_reference: str
    related_terms:     List[str] = []


class AdvanceRates(BaseModel):
    """Borrowing base advance rates by reserve category."""
    proved_developed_producing_pct: Optional[float] = None  # e.g. 65.0
    proved_non_producing_pct:       Optional[float] = None  # e.g. 35.0
    proved_undeveloped_pct:         Optional[float] = None  # e.g. 25.0
    hedge_agreements_pct:           Optional[float] = None  # e.g. 65.0


class BorrowingBase(BaseModel):
    """The borrowing base details."""
    amount_dollars:               float
    effective_date:               str
    next_redetermination_date:    Optional[str]  = None
    redetermination_schedule:     str
    advance_rates:                AdvanceRates


class TriggerEvent(BaseModel):
    """An event that triggers a change in the agreement's regime."""
    event_name:          str
    trigger_conditions:  List[str]
    consequences:        List[str]
    reversal_conditions: List[str] = []


class IndebtednessCap(BaseModel):
    """A cap on permitted indebtedness."""
    category:              str
    max_amount_dollars:    Optional[float] = None
    max_amount_description: Optional[str]  = None
    conditions:            List[str]
    section_reference:     str


class PrepaymentTrigger(BaseModel):
    """A mandatory prepayment trigger."""
    trigger_event:              str
    prepayment_amount_formula:  str
    applies_to_loan_type:       str
    section_reference:          str


class CollateralRequirements(BaseModel):
    """Collateral requirements summary."""
    trigger_period_only:          bool
    equity_pledge_domestic_pct:   Optional[float] = None   # e.g. 100.0
    equity_pledge_foreign_pct:    Optional[float] = None   # e.g. 66.67
    oil_gas_pv9_coverage_min_pct: Optional[float] = None   # e.g. 80.0
    oil_gas_pv9_coverage_max_pct: Optional[float] = None   # e.g. 80.0
    notes:                        Optional[str]   = None


class IntercreditorSummary(BaseModel):
    """Summary of the intercreditor agreement provisions."""
    standstill_period_days:    Optional[int]   = None    # e.g. 180
    payment_waterfall:         List[str]        = []     # ordered list
    second_lien_cap_dollars:   Optional[float] = None    # e.g. 2250000000
    purchase_option_exists:    bool             = False
    dip_financing_limit_dollars: Optional[float] = None  # e.g. 1000000000


class KeyDates(BaseModel):
    """Important dates in the agreement."""
    amendment_effective_date:       Optional[str] = None
    maturity_date:                  Optional[str] = None
    first_redetermination_date:     Optional[str] = None
    next_scheduled_redetermination: Optional[str] = None


class LiquidityThreshold(BaseModel):
    """A specific liquidity threshold requirement."""
    threshold_dollars: float
    applies_when:      str
    section_reference: str


# ── Master Schema ─────────────────────────────────────────────────────────────

class StructuredCreditAgreement(BaseModel):
    """
    Master schema for a fully structured credit agreement.
    This is the output of JSONStructurer and the input to all agents.
    """

    # ── Document metadata ──────────────────────────────────────────────────
    document_type:           str
    borrower:                str
    administrative_agent:    str
    effective_date:          str
    governing_law:           str
    original_agreement_date: Optional[str] = None

    # ── Parties ────────────────────────────────────────────────────────────
    parties: List[Party] = []

    # ── Financial covenants ────────────────────────────────────────────────
    financial_covenants: List[Covenant] = []

    # ── Pricing ────────────────────────────────────────────────────────────
    pricing_tiers: List[PricingTier] = []
    pricing_rule:  str = ""

    # ── Borrowing base ─────────────────────────────────────────────────────
    borrowing_base: Optional[BorrowingBase] = None

    # ── Definitions ────────────────────────────────────────────────────────
    key_definitions: List[KeyDefinition] = []

    # ── Triggers & caps ────────────────────────────────────────────────────
    trigger_events:    List[TriggerEvent]    = []
    indebtedness_caps: List[IndebtednessCap] = []

    # ── Prepayments ────────────────────────────────────────────────────────
    prepayment_triggers: List[PrepaymentTrigger] = []

    # ── Collateral ─────────────────────────────────────────────────────────
    collateral_requirements: Optional[CollateralRequirements] = None

    # ── Intercreditor ──────────────────────────────────────────────────────
    intercreditor_summary: Optional[IntercreditorSummary] = None

    # ── Dates ──────────────────────────────────────────────────────────────
    key_dates: Optional[KeyDates] = None

    # ── Liquidity thresholds ───────────────────────────────────────────────
    liquidity_thresholds: List[LiquidityThreshold] = []

    # ── Metadata (added by structurer) ─────────────────────────────────────
    _metadata: Optional[dict] = None
