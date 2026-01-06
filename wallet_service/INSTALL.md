# Installation and Configuration Guide

This guide provides step-by-step instructions for setting up and configuring all components of the wallet service application.

## 1. TigerBeetle

### Installation

Follow the official TigerBeetle documentation to install TigerBeetle on your system. You can find the installation instructions here: [https://docs.tigerbeetle.com/getting-started/installation](https://docs.tigerbeetle.com/getting-started/installation)

### Configuration

1.  **Create a data file:**
    ```bash
    tigerbeetle format --cluster=0 --replica=0 --replica-count=1 0_0.tigerbeetle
    ```
2.  **Start the TigerBeetle server:**
    ```bash
    tigerbeetle start --addresses=3000 0_0.tigerbeetle &
    ```
3.  **Set the `TB_REPLICA_ADDRESSES` environment variable:**
    ```bash
    export TB_REPLICA_ADDRESSES=3000
    ```

## 2. PostgreSQL

### Installation

Install PostgreSQL on your system. You can find the installation instructions for your operating system on the official PostgreSQL website: [https://www.postgresql.org/download/](https://www.postgresql.org/download/)

### Configuration

1.  **Create a new database:**
    ```sql
    CREATE DATABASE walletdb;
    ```
2.  **Create a new user:**
    ```sql
    CREATE USER user WITH PASSWORD 'password';
    ```
3.  **Grant privileges to the user:**
    ```sql
    GRANT ALL PRIVILEGES ON DATABASE walletdb TO user;
    ```
4.  **Set the `DATABASE_URL` environment variable:**
    ```bash
    export DATABASE_URL="postgresql://user:password@localhost/walletdb"
    ```
    (Replace `localhost` with the address of your PostgreSQL server if it's running on a different machine.)

## 3. Backend Wallet Service

### Installation

1.  **Navigate to the `wallet_service` directory:**
    ```bash
    cd wallet_service
    ```
2.  **Install the dependencies using Poetry:**
    ```bash
    poetry install
    ```

### Running the Service

1.  **Start the FastAPI application:**
    ```bash
    poetry run uvicorn main:app --reload
    ```
    The service will be running at `http://127.0.0.1:8000`.

## 4. Frontend Application

### Installation

1.  **Navigate to the `wallet_frontend` directory:**
    ```bash
    cd wallet_frontend
    ```
2.  **Install the dependencies using npm:**
    ```bash
    npm install
    ```

### Running the Application

1.  **Start the React development server:**
    ```bash
    npm run dev
    ```
    The frontend application will be running at `http://localhost:5173`.
