import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlalchemy.pool import StaticPool
from wallet_service.main import app, get_session
from wallet_service.models import Anchor, Merchant, Loan
from tigerbeetle import CreateAccountResult
import uuid

# Use an in-memory SQLite database with a static connection pool for tests.
engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@pytest.fixture(name="session")
def session_fixture():
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    SQLModel.metadata.drop_all(engine)

@pytest.fixture(name="client")
def client_fixture(session: Session):
    def get_session_override():
        return session
    app.dependency_overrides[get_session] = get_session_override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()

def test_create_anchor_conflict(client: TestClient, session: Session, mocker):
    """Tests that creating an anchor with a duplicate ledger ID returns a 409 conflict."""
    mock_error = mocker.Mock()
    mock_error.result = CreateAccountResult.EXISTS
    mock_error.index = 0
    mocker.patch("wallet_service.tigerbeetle_utils.tb_client.create_accounts", return_value=[mock_error])
    response = client.post("/anchors", json={"name": "Test Anchor", "region": "us-east-1", "base_currency": "USD"})
    assert response.status_code == 409

def test_update_wallet_status(client: TestClient, session: Session, mocker):
    """Tests that a merchant's wallet can be frozen and unfrozen."""
    mocker.patch("wallet_service.tigerbeetle_utils.tb_client.create_accounts", return_value=None)
    anchor = Anchor(
        id=uuid.uuid4(), name="Test Anchor", region="us-east-1", base_currency="USD",
        ledger_id=101, world_settlement_account=uuid.uuid4(),
        commission_revenue_account=uuid.uuid4(), dispute_hold_account=uuid.uuid4(),
        lender_capital_account=uuid.uuid4()
    )
    merchant = Merchant(
        id=uuid.uuid4(), anchor_id=anchor.id, kyc_status="approved",
        main_wallet_account=uuid.uuid4(), locked_wallet_account=uuid.uuid4()
    )
    session.add(anchor)
    session.add(merchant)
    session.commit()

    # Freeze the wallet
    response = client.put(f"/merchants/{merchant.id}/wallet/status", json={"frozen": True})
    assert response.status_code == 200
    assert response.json()["frozen"] == True

    # Unfreeze the wallet
    response = client.put(f"/merchants/{merchant.id}/wallet/status", json={"frozen": False})
    assert response.status_code == 200
    assert response.json()["frozen"] == False

def test_get_cash_flow_velocity(client: TestClient, session: Session, mocker):
    """Tests that the cash flow velocity is calculated correctly from TigerBeetle transfers."""
    mocker.patch("wallet_service.tigerbeetle_utils.tb_client.get_account_transfers", return_value=[mocker.Mock(credit=1000), mocker.Mock(credit=2000)])
    anchor = Anchor(
        id=uuid.uuid4(), name="Test Anchor", region="us-east-1", base_currency="USD",
        ledger_id=101, world_settlement_account=uuid.uuid4(),
        commission_revenue_account=uuid.uuid4(), dispute_hold_account=uuid.uuid4(),
        lender_capital_account=uuid.uuid4()
    )
    merchant = Merchant(
        id=uuid.uuid4(), anchor_id=anchor.id, kyc_status="approved",
        main_wallet_account=uuid.uuid4(), locked_wallet_account=uuid.uuid4()
    )
    session.add(anchor)
    session.add(merchant)
    session.commit()

    response = client.get(f"/merchants/{merchant.id}/cash-flow-velocity")
    assert response.status_code == 200
    data = response.json()
    assert data["total_volume_last_30d"] == 3000

def test_create_payout_with_outstanding_interest(client: TestClient, session: Session, mocker):
    """Tests that a payout is blocked if there is an outstanding interest payment."""
    mocker.patch("wallet_service.tigerbeetle_utils.tb_client.create_transfers", return_value=None)
    anchor = Anchor(
        id=uuid.uuid4(), name="Test Anchor", region="us-east-1", base_currency="USD",
        ledger_id=101, world_settlement_account=uuid.uuid4(),
        commission_revenue_account=uuid.uuid4(), dispute_hold_account=uuid.uuid4(),
        lender_capital_account=uuid.uuid4()
    )
    merchant_main_wallet = uuid.uuid4()
    interest_payable_account = uuid.uuid4()
    merchant = Merchant(
        id=uuid.uuid4(), anchor_id=anchor.id, kyc_status="approved",
        main_wallet_account=merchant_main_wallet, locked_wallet_account=uuid.uuid4()
    )
    loan = Loan(
        id=uuid.uuid4(), merchant_id=merchant.id, active=True, repayment_split_rate=0.2,
        principal_account=uuid.uuid4(), interest_account=uuid.uuid4(),
        repayment_account=uuid.uuid4(), interest_payable_account=interest_payable_account
    )
    session.add(anchor)
    session.add(merchant)
    session.add(loan)
    session.commit()

    mocker.patch(
        "wallet_service.tigerbeetle_utils.tb_client.get_account_balances",
        return_value={str(merchant_main_wallet): 10000, str(interest_payable_account): 1}
    )

    trace_id = uuid.uuid4()
    response = client.post(
        "/payouts",
        json={"trace_id": str(trace_id), "merchant_id": str(merchant.id), "amount": 500}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Outstanding interest payment"
