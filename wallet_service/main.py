from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session, select, func
from tigerbeetle import TransferFlags, CreateAccountResult
import uuid
from datetime import datetime, timedelta
import random

from wallet_service.database import create_db_and_tables, get_session
from wallet_service.models import Anchor, Merchant, Loan, Transaction
from wallet_service.tigerbeetle_utils import tb_client

@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    yield

app = FastAPI(lifespan=lifespan)

# Chart of Accounts
class ChartOfAccounts:
    ASSETS, LIABILITIES, INCOME, LOAN_PRINCIPAL = 1000, 2000, 3000, 4000
    WORLD_SETTLEMENT_ACCOUNT, COMMISSION_REVENUE, DISPUTE_HOLD_ACCOUNT = 1001, 3001, 2001
    MAIN_WALLET, LOCKED_WALLET, LENDER_CAPITAL_ACCOUNT = 2002, 2003, 1002
    LOAN_REPAYMENT_ACCOUNT, INTEREST_PAYABLE = 2004, 2005
    LOAN_PRINCIPAL_ACCOUNT, LOAN_INTEREST_ACCOUNT = 4001, 3002

# --- Pydantic Models ---
class AnchorCreate(BaseModel): name: str; region: str; base_currency: str
class MerchantCreate(BaseModel): merchant_uuid: uuid.UUID; kyc_status: str
class LoanCreate(BaseModel): trace_id: uuid.UUID; merchant_id: uuid.UUID; amount: int = Field(gt=0); repayment_split_rate: float = Field(gt=0, le=1)
class CollectionCreate(BaseModel): transaction_id: uuid.UUID; merchant_id: uuid.UUID; amount: int = Field(gt=0); commission_rate: float = Field(ge=0, le=1, default=0)
class PayoutRequest(BaseModel): trace_id: uuid.UUID; merchant_id: uuid.UUID; amount: int = Field(gt=0)
class WalletStatusUpdate(BaseModel): frozen: bool


@app.get("/")
def read_root(): return {"message": "Welcome to the Wallet Service"}

# --- Module A: Multi-Tenant Wallet Management ---
@app.post("/anchors", response_model=Anchor, status_code=201)
def create_anchor(anchor_data: AnchorCreate, session: Session = Depends(get_session)):
    max_ledger_id = session.exec(select(func.max(Anchor.ledger_id))).first()
    ledger_id = (max_ledger_id or 100) + 1

    accounts = {
        "world_settlement": uuid.uuid4(), "commission_revenue": uuid.uuid4(),
        "dispute_hold": uuid.uuid4(), "lender_capital": uuid.uuid4()
    }
    accounts_data = [
        {'id': accounts["world_settlement"].int, 'ledger': ledger_id, 'code': ChartOfAccounts.WORLD_SETTLEMENT_ACCOUNT},
        {'id': accounts["commission_revenue"].int, 'ledger': ledger_id, 'code': ChartOfAccounts.COMMISSION_REVENUE},
        {'id': accounts["dispute_hold"].int, 'ledger': ledger_id, 'code': ChartOfAccounts.DISPUTE_HOLD_ACCOUNT},
        {'id': accounts["lender_capital"].int, 'ledger': ledger_id, 'code': ChartOfAccounts.LENDER_CAPITAL_ACCOUNT},
    ]
    errors = tb_client.create_accounts(accounts_data)
    if errors:
        for error in errors:
            if error.result == CreateAccountResult.EXISTS:
                raise HTTPException(status_code=409, detail=f"Account already exists: {error.index}")
        raise HTTPException(status_code=500, detail="Failed to create anchor accounts")

    anchor = Anchor(
        name=anchor_data.name, region=anchor_data.region, base_currency=anchor_data.base_currency,
        ledger_id=ledger_id, world_settlement_account=accounts["world_settlement"],
        commission_revenue_account=accounts["commission_revenue"],
        dispute_hold_account=accounts["dispute_hold"],
        lender_capital_account=accounts["lender_capital"]
    )
    session.add(anchor)
    session.commit()
    session.refresh(anchor)
    return anchor

@app.post("/anchors/{anchor_id}/merchants", response_model=Merchant, status_code=201)
def create_merchant_wallet(anchor_id: uuid.UUID, merchant_data: MerchantCreate, session: Session = Depends(get_session)):
    anchor = session.get(Anchor, anchor_id)
    if not anchor: raise HTTPException(404, "Anchor not found")

    accounts = {"main_wallet": uuid.uuid4(), "locked_wallet": uuid.uuid4()}
    accounts_data = [
        {'id': accounts["main_wallet"].int, 'user_data_128': merchant_data.merchant_uuid.int, 'ledger': anchor.ledger_id, 'code': ChartOfAccounts.MAIN_WALLET},
        {'id': accounts["locked_wallet"].int, 'user_data_128': merchant_data.merchant_uuid.int, 'ledger': anchor.ledger_id, 'code': ChartOfAccounts.LOCKED_WALLET}
    ]
    errors = tb_client.create_accounts(accounts_data)
    if errors: raise HTTPException(500, "Failed to create merchant wallets")

    merchant = Merchant(
        id=merchant_data.merchant_uuid, anchor_id=anchor_id, kyc_status=merchant_data.kyc_status,
        main_wallet_account=accounts["main_wallet"], locked_wallet_account=accounts["locked_wallet"]
    )
    session.add(merchant)
    session.commit()
    session.refresh(merchant)
    return merchant

@app.put("/merchants/{merchant_id}/wallet/status", response_model=Merchant)
def update_wallet_status(merchant_id: uuid.UUID, status_update: WalletStatusUpdate, session: Session = Depends(get_session)):
    merchant = session.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(status_code=404, detail="Merchant not found")

    merchant.frozen = status_update.frozen
    session.add(merchant)
    session.commit()
    session.refresh(merchant)
    return merchant

# --- Module B & C: Collections & Lending ---
@app.post("/collections", status_code=201)
def create_collection(collection_data: CollectionCreate, session: Session = Depends(get_session)):
    merchant = session.get(Merchant, collection_data.merchant_id)
    if not merchant: raise HTTPException(404, "Merchant not found")
    if merchant.frozen: raise HTTPException(403, "Wallet is frozen")

    anchor = session.get(Anchor, merchant.anchor_id)
    transfers_data, amount = [], collection_data.amount
    ledger_id, world_settlement_id = anchor.ledger_id, anchor.world_settlement_account.int
    main_wallet_id = merchant.main_wallet_account.int

    loan = session.exec(select(Loan).where(Loan.merchant_id == merchant.id, Loan.active == True)).first()
    if loan:
        repayment = int(amount * loan.repayment_split_rate)
        transfers_data.append({'id': uuid.uuid4().int, 'debit_account_id': world_settlement_id, 'credit_account_id': loan.repayment_account.int, 'amount': repayment, 'ledger': ledger_id, 'code': 3, 'user_data_128': collection_data.transaction_id.int})
        amount -= repayment

    transfers_data.insert(0, {'id': collection_data.transaction_id.int, 'debit_account_id': world_settlement_id, 'credit_account_id': main_wallet_id, 'amount': amount, 'ledger': ledger_id, 'code': 1, 'user_data_128': collection_data.transaction_id.int})

    commission = int(collection_data.amount * collection_data.commission_rate)
    if commission > 0:
        transfers_data[0]['flags'] = TransferFlags.LINKED
        transfers_data.append({'id': uuid.uuid4().int, 'debit_account_id': main_wallet_id, 'credit_account_id': anchor.commission_revenue_account.int, 'amount': commission, 'ledger': ledger_id, 'code': 2, 'user_data_128': collection_data.transaction_id.int})

    if tb_client.create_transfers(transfers_data): raise HTTPException(500, "Failed to process collection")

    transaction = Transaction(id=collection_data.transaction_id, merchant_id=merchant.id, amount=collection_data.amount, type="credit", status="completed")
    session.add(transaction)
    session.commit()

    return {"status": "success"}

@app.post("/loans", response_model=Loan, status_code=201)
def disburse_loan(loan_data: LoanCreate, session: Session = Depends(get_session)):
    merchant = session.get(Merchant, loan_data.merchant_id)
    if not merchant: raise HTTPException(404, "Merchant not found")
    anchor = session.get(Anchor, merchant.anchor_id)
    ledger_id = anchor.ledger_id

    accounts = {"principal": uuid.uuid4(), "interest": uuid.uuid4(), "repayment": uuid.uuid4(), "interest_payable": uuid.uuid4()}
    accounts_data = [
        {'id': accounts["principal"].int, 'ledger': ledger_id, 'code': ChartOfAccounts.LOAN_PRINCIPAL_ACCOUNT},
        {'id': accounts["interest"].int, 'ledger': ledger_id, 'code': ChartOfAccounts.LOAN_INTEREST_ACCOUNT},
        {'id': accounts["repayment"].int, 'ledger': ledger_id, 'code': ChartOfAccounts.LOAN_REPAYMENT_ACCOUNT},
        {'id': accounts["interest_payable"].int, 'ledger': ledger_id, 'code': ChartOfAccounts.INTEREST_PAYABLE},
    ]
    if tb_client.create_accounts(accounts_data): raise HTTPException(500, "Failed to create loan accounts")

    transfer_data = {'id': loan_data.trace_id.int, 'debit_account_id': anchor.lender_capital_account.int, 'credit_account_id': merchant.main_wallet_account.int, 'amount': loan_data.amount, 'ledger': ledger_id, 'code': 4, 'user_data_128': loan_data.trace_id.int}
    if tb_client.create_transfers([transfer_data]): raise HTTPException(500, "Failed to disburse loan")

    loan = Loan(
        merchant_id=merchant.id, repayment_split_rate=loan_data.repayment_split_rate,
        principal_account=accounts["principal"], interest_account=accounts["interest"],
        repayment_account=accounts["repayment"], interest_payable_account=accounts["interest_payable"]
    )
    session.add(loan)
    session.commit()
    session.refresh(loan)
    return loan

# --- Module C: Lending Integration ---
@app.get("/merchants/{merchant_id}/cash-flow-velocity")
def get_cash_flow_velocity(merchant_id: uuid.UUID, session: Session = Depends(get_session)):
    merchant = session.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(status_code=404, detail="Merchant not found")

    transfers = tb_client.get_account_transfers(str(merchant.main_wallet_account))
    total_volume = sum(t.credit for t in transfers)

    daily_avg_balance = total_volume / 30 if total_volume > 0 else 0
    repayment_capacity = daily_avg_balance * 0.5

    return {
        "total_volume_last_30d": total_volume,
        "daily_avg_balance": daily_avg_balance,
        "repayment_capacity": repayment_capacity,
    }

# --- Module D: Settlement (Payouts) ---
@app.post("/payouts", status_code=200)
def create_payout(payout_data: PayoutRequest, session: Session = Depends(get_session)):
    merchant = session.get(Merchant, payout_data.merchant_id)
    if not merchant: raise HTTPException(404, "Merchant not found")
    if merchant.frozen: raise HTTPException(403, "Wallet is frozen")

    anchor = session.get(Anchor, merchant.anchor_id)
    loan = session.exec(select(Loan).where(Loan.merchant_id == merchant.id, Loan.active == True)).first()

    main_wallet_id_str = str(merchant.main_wallet_account)
    accounts_to_check = [main_wallet_id_str]
    if loan:
        accounts_to_check.append(str(loan.interest_payable_account))

    balances = tb_client.get_account_balances(accounts_to_check)
    if balances.get(main_wallet_id_str, 0) < payout_data.amount:
        raise HTTPException(400, "Insufficient funds")
    if loan and balances.get(str(loan.interest_payable_account), 0) > 0:
        raise HTTPException(400, "Outstanding interest payment")

    pending_transfer_id = uuid.uuid4().int
    transfer_data = {'id': pending_transfer_id, 'debit_account_id': merchant.main_wallet_account.int, 'credit_account_id': anchor.world_settlement_account.int, 'amount': payout_data.amount, 'ledger': anchor.ledger_id, 'code': 5, 'flags': TransferFlags.PENDING, 'user_data_128': payout_data.trace_id.int}

    errors = tb_client.create_transfers([transfer_data])
    if errors: raise HTTPException(500, "Failed to create pending transfer")

    bank_succeeded = random.random() > 0.1
    transfer_data['flags'] = TransferFlags.POST_PENDING_TRANSFER if bank_succeeded else TransferFlags.VOID_PENDING_TRANSFER
    errors = tb_client.create_transfers([transfer_data])
    if errors: raise HTTPException(500, "Failed to finalize transfer")

    status = "completed" if bank_succeeded else "failed"
    transaction = Transaction(id=payout_data.trace_id, merchant_id=merchant.id, amount=payout_data.amount, type="debit", status=status)
    session.add(transaction)
    session.commit()

    return {"payout_status": status}
