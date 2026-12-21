@echo off

cd /d C:\sistema_devolucao

call venv\Scripts\activate

python manage.py runserver

pause