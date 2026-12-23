from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool


def create_reservations_router(
    mark_reservation_cancelled
):
    router = APIRouter(tags=["Reservations"])

    @router.post("/cancel_reservation/")
    async def cancel_reservation_frontend(payload: dict):

        salon_id = payload.get("salonId")
        rezervirao = payload.get("rezervirao")
        od = payload.get("od")
        do = payload.get("do")
        datum = payload.get("datum")

        if not all([
            salon_id,
            rezervirao,
            od,
            do,
            datum
        ]):
            return {
                "success": False,
                "error": "Nedostaju podaci"
            }

        uspjeh = await run_in_threadpool(
            mark_reservation_cancelled,
            salon_id,
            rezervirao,
            od,
            do,
            datum
        )

        if uspjeh:
            return {"success": True}

        return {
            "success": False,
            "error": (
                f"Nije moguće otkazati termin za {rezervirao}"
            )
        }

    return router