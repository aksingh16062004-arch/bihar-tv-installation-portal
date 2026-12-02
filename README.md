# Bihar TV Installation Portal — Live-ready starter

## Included
- Secure session login with owner/staff roles
- Password hashing
- School name, UDISE, address, Bihar district dropdown
- 1–2 TVs per school
- TV serial number + image upload
- Owner dashboard
- ₹700 revenue / TV
- ₹500 staff payment / TV
- ₹200 profit / TV
- Staff payment update
- CSV export
- SQLite database
- Docker/Gunicorn deployment files

## Default credentials
Username: owner
Password: ChangeMe123!

Username: staff
Password: ChangeMe123!

CHANGE THESE BEFORE REAL USE.

## Run locally
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python app.py
Open http://localhost:5000

## Production
Set SECRET_KEY to a long random value and use a managed persistent database/storage for serious scale.
The included SQLite setup is suitable for a small pilot; for a large multi-staff deployment, move the DB to PostgreSQL and uploads to object storage.
