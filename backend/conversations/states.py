from enum import Enum


class ConversationState(str, Enum):

    IDLE = "idle"
    SELECT_SALON = "select_salon"
    SELECT_SERVICE = "select_service"
    LOADING_APPOINTMENTS = "loading_appointments"
    SELECT_APPOINTMENT = "select_appointment"
    SELECT_CANCELLATION = "select_cancellation"