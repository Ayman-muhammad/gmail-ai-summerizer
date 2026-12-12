#!/bin/bash
# ==========================================================
# KenApp VPN - Setup & Build Script
# Author: Ayman
# Description: Automates backend setup and Android build
# ==========================================================

# Auto-detect and move to the project directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || { echo "❌ Failed to access project directory"; exit 1; }

# --- COLORS ---
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}🔧 Starting KenApp VPN setup...${NC}"

# --- STEP 1: CHECK PYTHON INSTALLATION ---
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}❌ Python3 not found. Please install Python 3.8 or newer.${NC}"
    exit 1
fi

# --- STEP 2: SETUP BACKEND ENVIRONMENT ---
echo -e "${YELLOW}📦 Setting up backend environment...${NC}"
if [ ! -d "backend" ]; then
    echo -e "${RED}❌ backend/ folder not found! Make sure you're in kenapp-vpn/.${NC}"
    exit 1
fi

cd backend || exit 1

# Create virtual environment if missing
if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo -e "${GREEN}✅ Virtual environment created.${NC}"
fi

# Activate venv
source venv/bin/activate

# Install dependencies
pip install --upgrade pip
if [ -f "requirements.txt" ]; then
    pip install -r requirements.txt
else
    echo -e "${YELLOW}⚠️ No requirements.txt found, skipping dependency installation.${NC}"
fi

echo -e "${GREEN}✅ Python dependencies installed.${NC}"

# --- STEP 3: RUN FASTAPI BACKEND ---
echo -e "${YELLOW}🚀 Starting FastAPI backend (http://127.0.0.1:8000)...${NC}"
nohup uvicorn main:app --host 0.0.0.0 --port 8000 > ../backend.log 2>&1 &
echo $! > ../backend.pid
echo -e "${GREEN}✅ Backend is running in background (PID saved to backend.pid).${NC}"

# --- STEP 4: BUILD ANDROID APP ---
cd ../android || { echo -e "${RED}❌ android/ folder not found!${NC}"; exit 1; }

echo -e "${YELLOW}📱 Building Android app...${NC}"

if command -v gradle &> /dev/null; then
    gradle assembleDebug
    echo -e "${GREEN}✅ Android APK built successfully (check app/build/outputs/apk/).${NC}"
else
    echo -e "${RED}⚠️ Gradle not found! Please build manually using Android Studio.${NC}"
fi

# --- STEP 5: VERIFY CONFIGS ---
cd ../configs || { echo -e "${RED}⚠️ configs/ folder missing!${NC}"; exit 1; }

if [ -f "free_servers.json" ]; then
    echo -e "${GREEN}🌍 Free servers found in configs/free_servers.json${NC}"
else
    echo -e "${YELLOW}⚠️ No free_servers.json found. You may need to add your VPN servers.${NC}"
fi

# --- STEP 6: DONE ---
cd ..
echo -e "${GREEN}✨ Setup complete!${NC}"
echo -e "${YELLOW}To stop the backend, run:${NC} ${GREEN}kill \$(cat backend.pid)${NC}"
echo -e "${YELLOW}To activate the backend environment manually:${NC} ${GREEN}source backend/venv/bin/activate${NC}"
echo -e "${GREEN}KenApp VPN setup finished successfully!${NC}"
