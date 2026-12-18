release: flask --app school_hiring init-db
web: gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 wsgi:app
worker: flask --app school_hiring run-notification-worker
