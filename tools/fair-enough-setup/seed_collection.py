"""Create the `raise-local-data` collection in FAIR Enough's MongoDB.

Upstream's init_db() (app/db.py) creates four collections at startup, but all of
them point to the public test services (https://w3id.org/fair-enough/...), so an
evaluation with them would not use our local tests. This script runs at backend
startup (see prestart.sh), after upstream's step, and upserts one more collection:

  * the test list is read from upstream's own "fair-enough-data" collection in
    app/db.py (commented-out tests stay excluded), so it is identical to it;
  * only the URLs change: https://w3id.org/fair-enough/metrics/tests/<id>
    becomes <TESTS_API_URL>/tests/<id>, our local tests service.

No FAIR Enough code is changed.
"""
import datetime
import os
import re
import sys

from pymongo import MongoClient

from app.config import settings

DB_PY = "/app/app/db.py"
COLLECTION_ID = "raise-local-data"

src = open(DB_PY, encoding="utf-8").read()
block = re.search(r'collec_id = "fair-enough-data"(.*?)"author"', src, re.S)
if not block:
    sys.exit("seed_collection: fair-enough-data block not found in app/db.py")
test_ids = re.findall(
    r'^\s*f?"https://w3id\.org/fair-enough/metrics/tests/([a-z0-9-]+)"', block.group(1), re.M
)
if len(test_ids) != 22:
    sys.exit(f"seed_collection: expected 22 tests in fair-enough-data, found {len(test_ids)}")

tests_api = os.environ.get("TESTS_API_URL", settings.TESTS_API_URL).rstrip("/")
doc = {
    "_id": COLLECTION_ID,
    "title": "FAIR Enough data maturity indicators (RAISE local)",
    "description": "Same 22 tests as the upstream 'fair-enough-data' collection, "
    "served by the local fair-enough-metrics container.",
    "homepage": "https://github.com/MaastrichtU-IDS/fair-enough-metrics",
    "assessments": [f"{tests_api}/tests/{t}" for t in test_ids],
    "author": settings.ADMIN_ORCID,
    "created": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    "@id": f"{settings.BASE_URI}/collections/{COLLECTION_ID}",
    "@context": settings.CONTEXT,
}

client = MongoClient(settings.MONGODB_URL, serverSelectionTimeoutMS=30000)
client.evaluations["collections"].replace_one({"_id": COLLECTION_ID}, doc, upsert=True)
print(f"seed_collection: {COLLECTION_ID} -> {len(test_ids)} tests at {tests_api}/tests/")
