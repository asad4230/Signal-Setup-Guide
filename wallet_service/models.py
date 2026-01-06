from typing import Optional
from uuid import UUID, uuid4
from datetime import datetime
from sqlmodel import Field, SQLModel

class Anchor(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    name: str
    region: str
    base_currency: str
    ledger_id: int = Field(unique=True)

    world_settlement_account: UUID
    commission_revenue_account: UUID
    dispute_hold_account: UUID
    lender_capital_account: UUID

class Merchant(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    anchor_id: UUID = Field(foreign_key="anchor.id")
    kyc_status: str
    # DEPRECATED: TigerBeetle account flags are immutable. This is a temporary
    # application-level freeze. A more robust solution would involve using
    # the "Close Account" recipe.
    frozen: bool = Field(default=False)

    main_wallet_account: UUID
    locked_wallet_account: UUID

class Loan(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    merchant_id: UUID = Field(foreign_key="merchant.id")
    active: bool = True
    repayment_split_rate: float

    principal_account: UUID
    interest_account: UUID
    repayment_account: UUID
    interest_payable_account: UUID

class Transaction(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    merchant_id: UUID = Field(foreign_key="merchant.id")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    amount: int
    type: str  # "credit" or "debit"
    status: str # e.g., "completed", "failed", "pending"
