# Money Tracker

A 100% local personal finance web app built with **Python, Streamlit, pandas, and SQLite** for students, freelancers, young professionals, and families.

- **Currency:** INR (`₹`)
- **Dates:** `DD/MM/YYYY`
- **Privacy:** Runs strictly on your own computer (`127.0.0.1`). No paid APIs, no cloud sync, and no financial data leaves your machine.

---

## Features

1. **Import & Transactions:**
   - **Multi-User Profiles:** Create separate isolated profiles (with optional per-profile PIN lock) in the sidebar so different family members or individuals each have their own private transactions and summary.
   - Upload **CSV or Excel** bank statements (`.csv`, `.xlsx`, `.xls`).
   - Map `Date`, `Description`, `Debit`, and `Credit` columns and remember mappings per bank.
   - Automatic duplicate skipping when re-uploading a statement + one-click **Undo Batch**.
   - Manual **Cash Spending** entry.
2. **Categories & Learning Rules:**
   - 13 categories: `Food`, `Groceries`, `Transport`, `Rent`, `Bills`, `Shopping`, `Entertainment`, `Health`, `Education`, `Subscriptions`, `Income`, `Transfers`, `Other`.
   - Editable keyword & UPI merchant rules. Correcting a category teaches the app to categorize similar transactions automatically.
   - `Transfers` between your own accounts are excluded from income and spending totals.
3. **Monthly Summary:**
   - Monthly **Income**, **Spending**, **Net Savings**, and **Savings Rate** with month-over-month comparisons, category charts, and transaction drill-down.
4. **Subscriptions & Waste Alerts:**
   - Manual subscription tracking + automatic recurring-payment detection from statements.
   - 4 waste alerts: possible duplicate charges, multiple subscriptions of the same type, categories >25% above their 3-month average, and frequent small purchases.
5. **Saving Tips:**
   - Personalized tips computed from your real data, each showing exact monthly/yearly `₹` savings and how it was calculated.
6. **Receipt OCR:**
   - Upload receipt photos (`.jpg`, `.png`, `.webp`), extract merchant, date, and total locally with Tesseract OCR, edit before saving, and link to matching bank transactions so you never double-count.

---

## Quick Start (Beginner-Friendly)

1. **Install Tesseract OCR** (only needed for Receipt OCR):
   - **macOS (Homebrew):** `brew install tesseract`
   - **Ubuntu/Debian:** `sudo apt install tesseract-ocr`
   - **Windows:** install from the UB Mannheim Tesseract installer and add it to `PATH`.

2. **Open Terminal** and go to the project folder:
   ```bash
   cd /Users/harshagabbula/Downloads/Money_Tracker.project
   ```

3. **Create and activate a virtual environment** (first time only):
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

4. **Install Python dependencies** (first time only):
   ```bash
   pip install -r requirements.txt
   ```

5. **Start the app:**
   ```bash
   streamlit run app.py
   ```
   Open `http://127.0.0.1:8501` in your browser.

6. **Open on your Phone, iPad, or Tablet (same home Wi-Fi):**
   - First enable **App PIN Lock** under **1. Import & Transactions → Security & Backup** so other people on the same Wi-Fi cannot view your finances without your PIN.
   - Then run the multi-device launcher:
     ```bash
     ./run_lan.sh
     ```
   - Open the `http://<your-Mac-IP>:8501` URL printed in Terminal on your phone, iPad, or tablet browser.

7. **Try it with sample data:**
   - Click **🚀 Load Sample Data** on the **Monthly Summary** or **Upload Statement** page to populate 46 Indian UPI/bank transactions and 3 subscriptions in one click, OR manually upload `sample_data/hdfc_sample.csv`, `sample_data/sbi_sample.csv`, or `sample_data/sample_statement.xlsx`.
   - Test Receipt OCR with `sample_data/sample_receipt.png` (it matches the `04/12/2026` ₹1,890 Blinkit transaction in `hdfc_sample.csv` to demonstrate double-count prevention!).

---

## Deploying a Public Demo Link (Streamlit Community Cloud)

1. Push this repository to GitHub (`.gitignore` already excludes `data/` and `backups/`).
2. Go to [share.streamlit.io](https://share.streamlit.io/), select your repo, and set the main file to `app.py`.
3. `packages.txt` is already included so Streamlit Cloud installs `tesseract-ocr` automatically for Receipt OCR.
4. **Demo Note:** A public Streamlit Cloud instance shares storage across visitors and resets on restart — advise visitors to use **🚀 Load Sample Data** or sample files rather than real bank statements, and run the app locally on their own machine for real personal finances.

---

## Security & Privacy

- **Local-only server:** `.streamlit/config.toml` binds strictly to `127.0.0.1`, enables XSRF protection, and disables Streamlit usage telemetry (`gatherUsageStats = false`).
- **Database & file safety:** Parameterized SQL queries, exact integer paise arithmetic, UUID filenames for saved receipts, and `0700`/`0600` local file permissions for `data/`.
- **Optional PIN Lock:** Enable a local PIN/passcode under **Security & Backup** (stored hashed with `scrypt` + random salt, never plaintext).
- **Backup & Wipe:** Export a CSV or `.db` backup anytime, or delete all local financial data with typed `DELETE` confirmation.
- **Disk encryption:** Standard SQLite files are not encrypted at rest; keep macOS **FileVault** enabled for full-disk protection.
