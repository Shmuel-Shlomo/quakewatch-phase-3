import matplotlib
matplotlib.use('Agg')  # Force non-GUI backend before any other matplotlib import

import os
import logging
from logging.handlers import RotatingFileHandler
from flask import Flask
from dashboard import dashboard_blueprint
from utils import timestamp_to_str  # Import our custom filter

def create_app():
    flask_app = Flask(__name__)
    # use flask_app for everything inside the function
    return flask_app

if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', debug=True)
