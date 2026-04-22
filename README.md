# Waafir Demo Project

This project consists of a Python-based backend API and a Next.js frontend UI.

## Prerequisites

- [Docker](https://www.docker.com/get-started) and Docker Compose
- [Node.js](https://nodejs.org/) (v18+ recommended) and npm

---

## 🚀 Getting Started

### 1. Start the Backend (Docker)

The backend is containerized using Docker. To start it:

```bash
# From the project root
docker compose up --build
```

The API will be available at: `http://localhost:8000`

### 2. Start the Frontend (npm)

The frontend is a Next.js application located in the `waafir-ui` directory.

```bash
# Navigate to the frontend directory
cd waafir-ui

# Install dependencies
npm install

# Start the development server
npm run dev
```

The UI will be available at: `http://localhost:3000`

---

## 📁 Project Structure

- `/` (Root): Backend application (`main.py`), `Dockerfile`, and `docker-compose.yml`.
- `data/`: CSV data files used by the backend.
- `sql/`: SQL metrics and processing scripts.
- `waafir-ui/`: Next.js frontend application.

## 🛠️ Configuration

- **Backend Port:** 8000
- **Frontend Port:** 3000
- **Environment Variables:** See `docker-compose.yml` for backend settings.
