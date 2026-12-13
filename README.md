# ClinicMQ

Clinic Management System with Online Queue, built with Django.

## Requirements

- Python 3.12 or newer
- Internet connection (the database is hosted on Supabase PostgreSQL)

## How to run

Open a terminal in this folder and run these commands.

**1. Create and activate a virtual environment**

```
python -m venv venv
venv\Scripts\activate
```

(On macOS/Linux use `source venv/bin/activate` instead.)

**2. Install the packages**

```
pip install -r requirements.txt
```

**3. Check the `.env` file**

The `.env` file submitted with the project holds the database login. Make sure it is in this folder, next to `manage.py`. Nothing in it needs to be changed.

**4. Prepare the database**

```
python manage.py migrate
```

**5. Start the server**

```
python manage.py runserver
```

Open http://127.0.0.1:8000 in a browser.

## Logging in

Log in with an **email** and password.

Sample accounts for each role are listed in `sample_acc.txt` in this folder.

If there is no admin account yet, create the first one with:

```
python manage.py createsuperuser
```

After that, the admin can add doctors, nurses and other admins from the Staff page inside the system. Patients can register an account themselves from the login page.

## Notes

- Password reset emails are printed in the terminal running the server, unless email settings are filled in `.env`.
- Press `Ctrl + C` in the terminal to stop the server.
