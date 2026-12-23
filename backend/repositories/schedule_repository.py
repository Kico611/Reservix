class ScheduleRepository:

    def __init__(self, db):
        self.db = db

    def get_schedule(self, salon_id):

        schedule_ref = (
            self.db.collection("saloni")
            .document(salon_id)
            .collection("raspored")
        )

        for doc in schedule_ref.stream():
            yield {
                **doc.to_dict(),
                "datum": doc.id
            }