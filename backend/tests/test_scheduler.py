import unittest
from unittest.mock import MagicMock

from tasks.scheduler import create_scheduler


class TestScheduler(unittest.TestCase):

    def test_cleanup_job_registered(self):

        repository = MagicMock()

        scheduler = create_scheduler(repository)

        jobs = scheduler.get_jobs()

        self.assertEqual(len(jobs), 1)

        self.assertEqual(
            jobs[0].id,
            "cleanup_expired_data"
        )

        self.assertEqual(
            jobs[0].func,
            repository.cleanup_expired_data
        )

        self.assertFalse(scheduler.running)


if __name__ == "__main__":
    unittest.main()