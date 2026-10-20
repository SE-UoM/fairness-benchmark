"""Start FAIR-Checker's web server / API inside Docker.

Same app object as upstream's `python app.py --web`, which hard-codes
host="127.0.0.1" and debug=True (app.py, end of file). Here it listens on
0.0.0.0 so Docker can publish the port, and the Werkzeug debugger is off.
Nothing else is changed: importing `app` runs the same module-level setup
(config, metrics, background scheduler).
"""
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] {%(filename)s:%(lineno)d} %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
)

import app as fair_checker  # noqa: E402

fair_checker.socketio.run(
    fair_checker.app,
    host="0.0.0.0",
    port=5000,
    debug=False,
    log_output=False,
    allow_unsafe_werkzeug=True,  # Flask-SocketIO refuses Werkzeug outside debug mode otherwise
)
