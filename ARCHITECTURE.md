# Architecture Overview: Waafir Lending Metrics

This document describes the high-level architecture of the Waafir Lending Metrics project, covering the frontend, backend, data processing, and integration layers.

## 🏗️ High-Level Architecture

The system follows a modern decoupled architecture consisting of a **Next.js** frontend and a **FastAPI** backend, with **DuckDB** serving as the core analytical engine.

```mermaid
graph TD
    User([User Browser]) --> UI[Next.js Frontend]
    UI --> NextAPI[Next.js API Routes / Proxy]
    NextAPI --> Backend[FastAPI Backend]
    
    subgraph "Backend (Python)"
        Backend --> DuckDB[(DuckDB In-Memory)]
        Backend --> Plotly[Plotly Chart Factory]
        Backend --> SQL[SQL Metric Scripts]
    end
    
    subgraph "Data Layer"
        DuckDB --> CSVs[(CSV Data Files)]
        DuckDB --> SQL_Files[SQL Foundation/Metrics]
    end
```

---

## 💻 Frontend (waafir-ui)

Built with **Next.js 15**, the frontend handles user interaction, data visualization, and orchestration of the metrics pipeline.

- **Framework:** Next.js (App Router), TypeScript, Tailwind CSS.
- **Visualization:** [Plotly.js](https://plotly.com/javascript/) (via `react-plotly.js`) and [Recharts](https://recharts.org/).
- **State Management:** React Context (`DataContext.tsx`) for caching and sharing metrics across pages.
- **API Proxy:** Next.js API routes (in `src/app/api/`) act as a secure proxy to the backend, injecting API keys and environment variables.

---

## ⚙️ Backend (Minimal Waafir API)

The backend is a **FastAPI** application designed for high-performance analytical processing.

- **Framework:** FastAPI (Python 3.11).
- **Core Engine:** **DuckDB**. It loads CSV files into in-memory tables and executes complex analytical SQL queries.
- **Chart Factory:** A specialized class that transforms DuckDB query results into serialized Plotly JSON objects, which the frontend can render directly.
- **Persistence:** In the current demo, data is loaded from local CSVs in the `data/` directory, and state is maintained in-memory.

---

## 📊 Data Processing Pipeline

The project uses a multi-stage SQL pipeline to transform raw lending data into actionable metrics.

1.  **Ingestion:** CSV files (`loans.csv`, `borrowers.csv`, etc.) are loaded into DuckDB tables.
2.  **Foundation (Recursive SQL):** `recursive_loan_state.sql` processes loans to track state changes over time (e.g., DPD - Days Past Due, Status).
3.  **Metrics Generation:** Specialized SQL scripts in `sql/metrics/` (Risk, Credit, Pricing, Impact) aggregate data.
4.  **Serialization:** The backend converts these aggregates into interactive charts or raw JSON for the UI.

---

## 🐳 Deployment & Infrastructure

- **Containerization:** The backend and its dependencies are packaged via a `Dockerfile`.
- **Orchestration:** `docker-compose.yml` manages the backend service and its environment.
- **Networking:** The frontend (typically on port 3000) communicates with the backend (port 8000) through standardized REST endpoints.

---

## 🛠️ Tech Stack Summary

| Layer | Technology |
| :--- | :--- |
| **Frontend** | Next.js, React, TypeScript, Tailwind |
| **Backend** | FastAPI, Python |
| **Database/OLAP** | DuckDB |
| **Visuals** | Plotly, Recharts |
| **Infrastructure** | Docker, Docker Compose |
