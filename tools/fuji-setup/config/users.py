# F-UJI API users (HTTP Basic auth). Credentials come from fuji-setup/.env
# instead of the upstream default (marvel:wonderwoman).
import os

fuji_users = {os.environ.get("FUJI_USER", "raise"): os.environ["FUJI_PASSWORD"]}
