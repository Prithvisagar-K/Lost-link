# CampusFind – Smart College Lost & Found Management System

CampusFind is a full-stack college lost-and-found management system built with **Gradio**, **Python**, **SQLite**, **OpenCV + scikit-learn**, **UiPath Studio**, and **Twilio SMS**.

## Project Structure

```text
CampusFind/
├── app.py                  # Gradio web application
├── config.py               # Environment & threshold configuration
├── database.py             # SQLite schema & CRUD operations
├── matching.py             # OpenCV + TF-IDF + metadata matching engine
├── notifications.py        # Twilio SMS helper & duplicate prevention
├── uipath_integration.py   # UiPath payload queue & UiRobot.exe trigger
├── requirements.txt        # Python dependencies
├── .env.example            # Environment variable template
├── database/               # SQLite database (campusfind.db)
├── uploads/
│   ├── lost/               # Uploaded missing-item photos
│   └── found/              # Uploaded found-item photos
├── uipath/
│   └── CampusFindAutomation/
│       ├── project.json    # UiPath Studio project definition
│       ├── Main.xaml       # UiPath SMS notification workflow
│       └── queue/          # Structured JSON payloads for UiPath
└── logs/
    └── automation.log      # UiPath & Twilio automation logs
```

## Windows Installation & Setup

1. **Install Python Dependencies**
   ```powershell
   pip install -r requirements.txt
   ```

2. **Configure Environment Variables**
   Copy `.env.example` to `.env` and fill in your Twilio credentials:
   ```powershell
   Copy-Item .env.example .env
   ```
   Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_PHONE_NUMBER` in `.env`.

3. **UiPath Studio / Robot Setup**
   - Open `uipath/CampusFindAutomation/project.json` in **UiPath Studio** (24.10+ Windows target).
   - Ensure `UiPath.System.Activities` and `UiPath.WebAPI.Activities` packages are restored.
   - If `UiRobot.exe` is installed in a custom path, set `UIPATH_ROBOT_PATH` in `.env`.
   - When a match is detected, `uipath_integration.py` writes a JSON payload to `uipath/CampusFindAutomation/queue/match_<ID>.json` and invokes `UiRobot.exe execute --file Main.xaml --input "{\"in_MatchJsonPath\": \"...\"}"`.

4. **Run the Application**
   ```powershell
   python app.py
   ```
   Open `http://127.0.0.1:7860` in your browser.
