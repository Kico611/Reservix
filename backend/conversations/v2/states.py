from enum import Enum


class ConversationState(str, Enum):

    IDLE = "idle"
    MAIN_MENU = "main_menu"

    SELECT_SALON = "select_salon"
    SELECT_SERVICE = "select_service"
    SELECT_EMPLOYEE = "select_employee"
    SELECT_DATE = "select_date"
    SELECT_APPOINTMENT = "select_appointment"

    ENTER_CUSTOMER_NAME = "enter_customer_name"
    CONFIRM_BOOKING = "confirm_booking"

    VIEW_APPOINTMENTS = "view_appointments"
    SELECT_CANCELLATION = "select_cancellation"
    CONFIRM_CANCELLATION = "confirm_cancellation"