import logging
import firebase_admin

from firebase_admin import credentials, firestore
from core.config import FIREBASE_CREDENTIALS_PATH

logger = logging.getLogger(__name__)


def get_firestore_client():

    try:
        app = firebase_admin.get_app()

    except ValueError:

        cred = credentials.Certificate(
            str(FIREBASE_CREDENTIALS_PATH)
        )

        app = firebase_admin.initialize_app(cred)

        logger.info("Firebase uspješno inicijaliziran.")

    return firestore.client(app=app)