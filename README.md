# Gym Management System

A web-based program for running a gym: **members, trainers, membership plans, subscriptions, payments,
reports and user accounts**. It runs **on one computer only** (address `http://127.0.0.1:5000`) and works
**without internet** after the first start. No hosting, no domain, no cloud service.

---

## 1. Quick start (Windows 10 / 11)

1. **Install Python** (once). Download it from <https://www.python.org/downloads/>, run the installer and
   **tick the box "Add python.exe to PATH"**. (Python 3.10 or newer; if you already have it, skip this step.)
2. **Unzip** the project folder anywhere you like, for example onto the Desktop.
3. **Double-click `start.bat`.**
   * The first start takes about a minute: it creates a private Python environment and installs three small
     packages. **This is the only time the internet is needed.**
   * Your browser opens by itself. If it does not, open **http://127.0.0.1:5000**.
4. **Log in** with one of the accounts below.

To stop the program, close the black window. To start it again, double-click `start.bat` again.

## 2. Login accounts

| Role  | Username     | Password    | What the role can do |
|-------|--------------|-------------|----------------------|
| Admin | `admin`      | `Admin@123` | Everything, including trainers, plans, revenue report, deleting data and user accounts |
| Staff | `staff`      | `Staff@123` | Front-desk work: members, subscriptions, payments, membership report |
| Staff | `sara.staff` | `Staff@123` | Same as `staff` (second account) |

Change these passwords before real use: log in, open your name at the top right, choose **Change password**.
The administrator can also create new accounts and reset passwords under **Users**.
A full table of who may do what is in `docs/PERMISSIONS.md`.

## 3. What is in the program

| Menu item | What you can do |
|-----------|-----------------|
| Dashboard | Live statistics, charts, expiring subscriptions, recent payments and registrations |
| Members | Add, edit, view and delete members; search by name, phone or ID; filter by status and trainer |
| Trainers | Trainer list and details (admin: add, edit, delete) |
| Membership Plans | Plans with price and duration (admin: create, edit, activate / deactivate) |
| Subscriptions | Sell a plan to a member, renew, see active / expiring / expired subscriptions |
| Payments | Record payments (also instalments), search and filter the payment history |
| Reports | Membership report; Revenue report with any period (admin); CSV export; Print / Save as PDF |
| Users (admin) | Create accounts, disable / enable, set a new password |

## 4. Your data

* Everything is stored in one file: **`instance/gym.db`** (inside the project folder).
* **Backup:** close the program, then copy `instance/gym.db` to a safe place (USB stick, cloud drive).
  To restore, close the program and copy the file back.
* **Move to another computer:** copy the whole project folder. Keep `instance/gym.db` to keep the data.
* The sample data (40 members, 6 trainers, 6 plans, about 100 subscriptions and payments) has dates that are
  **relative to the day it was created**. If you run the demo weeks later, double-click
  **`reset_sample_data.bat`** to refresh it. **This deletes all data**, so use it only for demos.

## 5. Troubleshooting

| Problem | What to do |
|---------|-----------|
| "Python 3.10 or newer was not found" | Install Python (step 1) and tick **Add python.exe to PATH**, then double-click `start.bat` again |
| "The required packages could not be installed" | Connect the computer to the internet for the first start, then try again (or use the offline installation below) |
| "port is already in use" | The program is probably already open. Look for another black window, or use the browser tab that is open |
| The browser does not open | Open **http://127.0.0.1:5000** yourself |
| A security program blocks the black window | Allow `start.bat` / Python for this folder. Nothing is sent over the network |
| "The database could not be opened" | Restore your backup of `instance/gym.db`, or delete the file to start again with the sample data |
| You forgot the admin password | Run `reset_sample_data.bat` (deletes all data) or ask the administrator account holder to reset it under **Users** |

**Offline installation.** On a computer *with* internet run `python -m pip download -r requirements.txt -d wheels`
inside the project folder, then copy the project (including the new `wheels` folder) to the offline computer.
`start.bat` installs from `wheels` automatically.

## 6. Security notes

* The server listens on **127.0.0.1 only**: it cannot be reached from other computers.
* Passwords are stored as salted hashes, every form is protected against CSRF, pages are served with a strict
  Content-Security-Policy, and repeated wrong passwords temporarily block login attempts.
* This is a local application on Flask's built-in development server, which is the right size for one gym computer.

## 7. For developers and evaluators

```
gym_management_system/
|-- app/               the application (routes, services, models, templates, static files, utils)
|   |-- routes/        web pages (one file per module), only request/response handling
|   |-- services/      business rules and all SQL queries
|   |-- models/        one class per database table
|   |-- templates/     HTML (Jinja2) pages
|   `-- static/        CSS, JavaScript, Bootstrap 5, Bootstrap Icons, Chart.js (stored locally)
|-- instance/gym.db    the SQLite database (sample data included)
|-- scripts/           seed_database.py (sample data), make_permissions_doc.py, make_erd.py
|-- tests/             automated tests (unittest)
|-- docs/              documentation (Word + PDF), ERD diagram, permissions, demo plan, code guide
|-- config.py   run.py   requirements.txt   start.bat   reset_sample_data.bat   start.sh
```

* Run all tests: `python -m unittest discover -s tests -v` (about 5 minutes; use the project's `.venv`).
* Regenerate sample data: `python scripts/seed_database.py --reset`
* Start by hand: `python run.py` (add `--open-browser` to open the browser, `--check` to only verify the setup).
* Documentation: `docs/Gym_Management_System_Documentation.pdf` (and `.docx`).
* Linux / macOS: `./start.sh` does the same as `start.bat`.
