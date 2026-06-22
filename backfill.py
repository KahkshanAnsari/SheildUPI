import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime, timezone

# Initialize
cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

def backfill_timestamps():
    docs = db.collection('transactions').stream()
    count = 0
    for doc in docs:
        # Check if timestamp is missing
        if 'timestamp' not in doc.to_dict():
            # Set to current time (or any default)
            db.collection('transactions').document(doc.id).update({
                "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            })
            count += 1
    print(f"Updated {count} documents with a timestamp.")

backfill_timestamps()