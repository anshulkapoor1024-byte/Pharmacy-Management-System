# Pharmacy Management System

A student project built with **Python, Streamlit and MySQL** to manage pharmacy inventory and day-to-day transactions through a simple web dashboard.

## Team Members

- Anshul Kapoor
- Ashish
- Abuzar
- Abhay
- Jasmine

## Project Overview

The system helps a pharmacy maintain medicine records, monitor stock and expiry dates, record purchases and sales, and review business activity. It has separate Admin and Cashier experiences with role-based permissions.

## Main Features

- Admin and Cashier login with password hashing (PBKDF2-SHA256)
- Failed-login tracking and temporary account lockout
- User sign-up requests with admin approval
- Medicine inventory: add, edit, delete and search
- Low-stock and expiry alerts
- Purchase recording and supplier selection
- Sales/billing and customer selection
- Dashboard summaries, sales and purchase reporting
- Multiple dashboard colour themes

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend / UI | Streamlit |
| Backend logic | Python |
| Database | MySQL |
| Database connector | mysql-connector-python |
| Data handling | pandas |

## Project Structure

```text
Pharmacy-Management-System/
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
├── .env.example
└── database/
    └── schema.sql
```

## Requirements

- Python 3.10 or newer
- MySQL Server (and optionally MySQL Workbench)
- pip

## Setup on Windows

1. Install Python and MySQL Server.
2. Open PowerShell in this project folder.
3. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

4. Install packages:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

5. Create the database and tables. In MySQL Workbench, open `database/schema.sql` and execute it. If you already have a working `pharmacy_management` database, **do not drop it or recreate it**; keep your existing data. `CREATE TABLE IF NOT EXISTS` will not replace existing tables.
6. Start the application:

   ```powershell
   python -m streamlit run app.py
   ```

7. In the app's left sidebar, enter your MySQL host, username, password and database name (`pharmacy_management` by default), then click **Test Connection**.
8. After connecting, use your existing Admin/Cashier account to sign in. The app creates/updates its `users` table as needed.

## Database Notes

The application expects these tables and columns:

- `medicines`: `medicine_id`, `medicine_name`, `category`, `manufacturer`, `batch_no`, `purchase_price`, `selling_price`, `quantity`, `expiry_date`
- `customers`: `customer_id`, `customer_name`
- `suppliers`: `supplier_id`, `supplier_name`
- `sales`: `sale_id`, `medicine_id`, `customer_id`, `sale_date`, `quantity`, `total_amount`
- `purchases`: `purchase_id`, `medicine_id`, `supplier_id`, `purchase_date`, `quantity`, `total_amount`
- `users`: created and maintained by the application

If your existing database uses different column names or extra required fields, preserve your database and adjust the schema/application to match rather than deleting tables.

## Security and GitHub Publishing

- Never upload your MySQL password, `.env`, database dump, customer records, or real user data to GitHub.
- `.gitignore` excludes common secret/configuration files, but always inspect the files before publishing.
- Passwords in the application are stored as PBKDF2-SHA256 hashes, not plain text.
- Use a dedicated MySQL account with only the permissions the application needs instead of exposing a production root account.
- Do not publish real screenshots containing passwords, personal customer details or confidential data.

## Current Scope / Future Improvements

- Move database credentials from the sidebar to environment variables or Streamlit secrets.
- Add automated database backups and restore tools.
- Add PDF/Excel report export and printable invoices.
- Add audit logs for user actions and inventory changes.
- Add automated tests and deployment configuration.

## Academic Project

This repository is prepared for the Pharmacy Management System academic project. Update this README with your course, semester, institution, guide name and repository URL if required by your department.


<img width="1903" height="1032" alt="Screenshot 2026-11-26 212330" src="https://github.com/user-attachments/assets/5bef7f7a-3964-49a3-8daf-681047051fb9" />
<img width="1521" height="927" alt="Screenshot 2026-11-26 212357" src="https://github.com/user-attachments/assets/e98cc95a-1529-4579-92eb-fb43302a3f7d" />
<img width="1491" height="668" alt="Screenshot 2026-11-26 212415" src="https://github.com/user-attachments/assets/32745720-8eee-4e10-b2db-ff8f9ad36135" />



