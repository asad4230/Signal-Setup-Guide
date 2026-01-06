import { useState } from 'react';
import axios from 'axios';
import './App.css';

const API_URL = 'http://127.0.0.1:8000';

function App() {
  const [anchor, setAnchor] = useState(null);
  const [merchant, setMerchant] = useState(null);
  const [balances, setBalances] = useState(null);

  const createAnchor = async (e) => {
    e.preventDefault();
    const { name, region, base_currency } = e.target.elements;
    try {
      const response = await axios.post(`${API_URL}/anchors`, {
        name: name.value,
        region: region.value,
        base_currency: base_currency.value,
      });
      setAnchor(response.data);
    } catch (error) {
      console.error(error);
    }
  };

  const createMerchant = async (e) => {
    e.preventDefault();
    const { merchant_uuid, kyc_status } = e.target.elements;
    try {
      const response = await axios.post(`${API_URL}/anchors/${anchor.id}/merchants`, {
        merchant_uuid: merchant_uuid.value,
        kyc_status: kyc_status.value,
      });
      setMerchant(response.data);
    } catch (error) {
      console.error(error);
    }
  };

  return (
    <div className="App">
      <h1>Wallet Service</h1>

      <div className="form-container">
        <h2>Create Anchor</h2>
        <form onSubmit={createAnchor}>
          <input name="name" placeholder="Anchor Name" required />
          <input name="region" placeholder="Region" required />
          <input name="base_currency" placeholder="Base Currency" required />
          <button type="submit">Create Anchor</button>
        </form>
        {anchor && <pre>{JSON.stringify(anchor, null, 2)}</pre>}
      </div>

      {anchor && (
        <div className="form-container">
          <h2>Create Merchant</h2>
          <form onSubmit={createMerchant}>
            <input name="merchant_uuid" placeholder="Merchant UUID" required />
            <input name="kyc_status" placeholder="KYC Status" required />
            <button type="submit">Create Merchant</button>
          </form>
          {merchant && <pre>{JSON.stringify(merchant, null, 2)}</pre>}
        </div>
      )}
    </div>
  );
}

export default App;
