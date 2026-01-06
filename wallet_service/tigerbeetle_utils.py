from tigerbeetle import ClientSync as Client, Account, Transfer, AccountFilter
import os
import uuid
from datetime import datetime, timedelta

class TigerBeetleClient:
    def __init__(self):
        self.client = self._initialize_client()

    def _initialize_client(self):
        replica_addresses = os.environ.get("TB_REPLICA_ADDRESSES", "3000")
        return Client(cluster_id=0, replica_addresses=replica_addresses)

    def create_accounts(self, accounts_data):
        accounts = [Account(**data) for data in accounts_data]
        errors = self.client.create_accounts(accounts)
        return errors

    def create_transfers(self, transfers_data):
        transfers = [Transfer(**data) for data in transfers_data]
        errors = self.client.create_transfers(transfers)
        return errors

    def lookup_accounts(self, account_ids):
        ids = [uuid.UUID(acc_id).int for acc_id in account_ids]
        accounts = self.client.lookup_accounts(ids)
        return accounts

    def get_account_balances(self, account_ids):
        accounts = self.lookup_accounts(account_ids)
        balances = {}
        for account in accounts:
            balance = account.credits_posted - account.debits_posted
            balances[str(uuid.UUID(int=account.id))] = balance
        return balances

    def get_account_transfers(self, account_id):
        account_filter = AccountFilter(
            account_id=uuid.UUID(account_id).int,
            timestamp_min=int((datetime.utcnow() - timedelta(days=30)).timestamp() * 1e9),
            timestamp_max=0,
            limit=10000,
            flags=AccountFilter.Flags.CREDITS
        )
        transfers = self.client.get_account_transfers(account_filter)
        return transfers

tb_client = TigerBeetleClient()
