# ACSRF Frontend

React + Vite dashboard for ACSRF.

## Dev Setup

1. Install dependencies:

```powershell
npm install
```

2. Run the frontend dev server:

```powershell
npm run dev
```

3. Run the backend API separately from the project root:

```powershell
acsrf serve --port 8000
```

Frontend default URL: `http://localhost:5173`

## Build

```powershell
npm run build
npm run preview
```

## Main Features

- Dashboard metrics for node/relationship counts and S3 posture
- Graph explorer with predefined Cypher security queries
- Investigation and review workflows powered by FastAPI endpoints
- NL2Cypher query page for natural language security questions

## API Dependency

The frontend expects the backend API under `/api` (configured via Vite proxy).
