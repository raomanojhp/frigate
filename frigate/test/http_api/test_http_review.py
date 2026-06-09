import calendar
from datetime import datetime, timedelta, timezone

from fastapi import Request
from peewee import DoesNotExist

from frigate.api.auth import get_allowed_cameras_for_filter, get_current_user
from frigate.models import Event, Recordings, ReviewSegment, UserReviewStatus
from frigate.review.types import SeverityEnum
from frigate.test.http_api.base_http_test import AuthTestClient, BaseTestHttp


class TestHttpReview(BaseTestHttp):
    def setUp(self):
        super().setUp([Event, Recordings, ReviewSegment, UserReviewStatus])
        self.app = super().create_app()
        self.user_id = "admin"

        # Mock get_current_user for all tests
        # This mock uses headers set by AuthTestClient
        async def mock_get_current_user(request: Request):
            username = request.headers.get("remote-user")
            role = request.headers.get("remote-role")
            if not username or not role:
                from fastapi.responses import JSONResponse

                return JSONResponse(
                    content={"message": "No authorization headers."}, status_code=401
                )
            return {"username": username, "role": role}

        self.app.dependency_overrides[get_current_user] = mock_get_current_user

        async def mock_get_allowed_cameras_for_filter(request: Request):
            return ["front_door"]

        self.app.dependency_overrides[get_allowed_cameras_for_filter] = (
            mock_get_allowed_cameras_for_filter
        )

    def tearDown(self):
        self.app.dependency_overrides.clear()
        super().tearDown()

    def _create_two_camera_app(self):
        """Build an app whose config has a second camera (side_yard).

        The admin distribution endpoint spans every configured camera, so the
        cross-camera tests need more than the single default camera.
        """
        self.minimal_config["cameras"]["side_yard"] = {
            "ffmpeg": {
                "inputs": [{"path": "rtsp://10.0.0.2:554/video", "roles": ["detect"]}]
            },
            "detect": {"height": 1080, "width": 1920, "fps": 5},
        }
        app = super().create_app()

        async def mock_get_current_user(request: Request):
            username = request.headers.get("remote-user")
            role = request.headers.get("remote-role")
            if not username or not role:
                from fastapi.responses import JSONResponse

                return JSONResponse(
                    content={"message": "No authorization headers."}, status_code=401
                )
            return {"username": username, "role": role}

        app.dependency_overrides[get_current_user] = mock_get_current_user
        return app

    def _get_reviews(self, ids: list[str]):
        return list(
            ReviewSegment.select(ReviewSegment.id)
            .where(ReviewSegment.id.in_(ids))
            .execute()
        )

    def _get_recordings(self, ids: list[str]):
        return list(
            Recordings.select(Recordings.id).where(Recordings.id.in_(ids)).execute()
        )

    def _insert_user_review_status(self, review_id: str, reviewed: bool = True):
        UserReviewStatus.create(
            user_id=self.user_id,
            review_segment=ReviewSegment.get(ReviewSegment.id == review_id),
            has_been_reviewed=reviewed,
        )

    ####################################################################################################################
    ###################################  GET /review Endpoint   ########################################################
    ####################################################################################################################

    def test_get_review_that_overlaps_default_period(self):
        """Test that a review item that starts during the default period
        but ends after is included in the results."""
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("123456.random", now, now + 2)
            response = client.get("/review")
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 1

    def test_get_review_no_filters(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id, now - 2, now - 1)
            response = client.get("/review")
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 1
            assert response_json[0]["id"] == id
            assert response_json[0]["has_been_reviewed"] == False

    def test_get_review_with_time_filter_no_matches(self):
        """Test that review items outside the range are not returned."""
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id, now - 2, now - 1)
            super().insert_mock_review_segment(f"{id}2", now + 4, now + 5)
            params = {
                "after": now,
                "before": now + 3,
            }
            response = client.get("/review", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 0

    def test_get_review_with_time_filter(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id, now, now + 2)
            params = {
                "after": now - 1,
                "before": now + 3,
            }
            response = client.get("/review", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 1
            assert response_json[0]["id"] == id

    def test_get_review_with_limit_filter(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id = "123456.random"
            id2 = "654321.random"
            super().insert_mock_review_segment(id, now, now + 2)
            super().insert_mock_review_segment(id2, now + 1, now + 2)
            params = {
                "limit": 1,
                "after": now,
                "before": now + 3,
            }
            response = client.get("/review", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 1
            assert response_json[0]["id"] == id2

    def test_get_review_with_severity_filters_no_matches(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id, now, now + 2, SeverityEnum.detection)
            params = {
                "severity": "detection",
                "after": now - 1,
                "before": now + 3,
            }
            response = client.get("/review", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 1
            assert response_json[0]["id"] == id

    def test_get_review_with_severity_filters(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id, now, now + 2, SeverityEnum.detection)
            params = {
                "severity": "alert",
                "after": now - 1,
                "before": now + 3,
            }
            response = client.get("/review", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 0

    def test_get_review_with_all_filters(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id, now, now + 2)
            params = {
                "cameras": "front_door",
                "labels": "all",
                "zones": "all",
                "reviewed": 0,
                "limit": 1,
                "severity": "alert",
                "after": now - 1,
                "before": now + 3,
            }
            response = client.get("/review", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 1
            assert response_json[0]["id"] == id

    def test_get_review_with_reviewed_filter_unreviewed(self):
        """Test that reviewed=0 returns only unreviewed items."""
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id_unreviewed = "123456.unreviewed"
            id_reviewed = "123456.reviewed"
            super().insert_mock_review_segment(id_unreviewed, now, now + 2)
            super().insert_mock_review_segment(id_reviewed, now, now + 2)
            self._insert_user_review_status(id_reviewed, reviewed=True)

            params = {
                "reviewed": 0,
                "after": now - 1,
                "before": now + 3,
            }
            response = client.get("/review", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 1
            assert response_json[0]["id"] == id_unreviewed

    def test_get_review_with_reviewed_filter_reviewed(self):
        """Test that reviewed=1 returns only reviewed items."""
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id_unreviewed = "123456.unreviewed"
            id_reviewed = "123456.reviewed"
            super().insert_mock_review_segment(id_unreviewed, now, now + 2)
            super().insert_mock_review_segment(id_reviewed, now, now + 2)
            self._insert_user_review_status(id_reviewed, reviewed=True)

            params = {
                "reviewed": 1,
                "after": now - 1,
                "before": now + 3,
            }
            response = client.get("/review", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 1
            assert response_json[0]["id"] == id_reviewed

    ####################################################################################################################
    ###################################  GET /review/summary Endpoint   #################################################
    ####################################################################################################################
    def test_get_review_summary_all_filters(self):
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("123456.random")
            params = {
                "cameras": "front_door",
                "labels": "all",
                "zones": "all",
                "timezone": "utc",
            }
            response = client.get("/review/summary", params=params)
            assert response.status_code == 200
            response_json = response.json()
            # e.g. '2024-11-24'
            today_formatted = datetime.today().strftime("%Y-%m-%d")
            expected_response = {
                "last24Hours": {
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
                today_formatted: {
                    "day": today_formatted,
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
            }
            self.assertEqual(response_json, expected_response)

    def test_get_review_summary_no_filters(self):
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("123456.random")
            response = client.get("/review/summary")
            assert response.status_code == 200
            response_json = response.json()
            # e.g. '2024-11-24'
            today_formatted = datetime.today().strftime("%Y-%m-%d")
            expected_response = {
                "last24Hours": {
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
                today_formatted: {
                    "day": today_formatted,
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
            }
            self.assertEqual(response_json, expected_response)

    def test_get_review_summary_multiple_days(self):
        now = datetime.now()
        five_days_ago = datetime.today() - timedelta(days=5)

        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "123456.random", now.timestamp() - 2, now.timestamp() - 1
            )
            super().insert_mock_review_segment(
                "654321.random",
                five_days_ago.timestamp(),
                five_days_ago.timestamp() + 1,
            )
            response = client.get("/review/summary")
            assert response.status_code == 200
            response_json = response.json()
            # e.g. '2024-11-24'
            today_formatted = now.strftime("%Y-%m-%d")
            # e.g. '2024-11-19'
            five_days_ago_formatted = five_days_ago.strftime("%Y-%m-%d")
            expected_response = {
                "last24Hours": {
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
                today_formatted: {
                    "day": today_formatted,
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
                five_days_ago_formatted: {
                    "day": five_days_ago_formatted,
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
            }
            self.assertEqual(response_json, expected_response)

    def test_get_review_summary_multiple_in_same_day(self):
        now = datetime.now()
        five_days_ago = datetime.today() - timedelta(days=5)

        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("123456.random", now.timestamp())
            five_days_ago_ts = five_days_ago.timestamp()
            for i in range(20):
                super().insert_mock_review_segment(
                    f"123456_{i}.random_alert",
                    five_days_ago_ts,
                    five_days_ago_ts,
                    SeverityEnum.alert,
                )
            for i in range(15):
                super().insert_mock_review_segment(
                    f"123456_{i}.random_detection",
                    five_days_ago_ts,
                    five_days_ago_ts,
                    SeverityEnum.detection,
                )
            response = client.get("/review/summary")
            assert response.status_code == 200
            response_json = response.json()
            # e.g. '2024-11-24'
            today_formatted = now.strftime("%Y-%m-%d")
            # e.g. '2024-11-19'
            five_days_ago_formatted = five_days_ago.strftime("%Y-%m-%d")
            expected_response = {
                "last24Hours": {
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
                today_formatted: {
                    "day": today_formatted,
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 1,
                    "total_detection": 0,
                },
                five_days_ago_formatted: {
                    "day": five_days_ago_formatted,
                    "reviewed_alert": 0,
                    "reviewed_detection": 0,
                    "total_alert": 20,
                    "total_detection": 15,
                },
            }
            self.assertEqual(response_json, expected_response)

    def test_get_review_summary_multiple_in_same_day_with_reviewed(self):
        five_days_ago = datetime.today() - timedelta(days=5)

        with AuthTestClient(self.app) as client:
            five_days_ago_ts = five_days_ago.timestamp()
            for i in range(10):
                id = f"123456_{i}.random_alert_not_reviewed"
                super().insert_mock_review_segment(
                    id, five_days_ago_ts, five_days_ago_ts, SeverityEnum.alert
                )
            for i in range(10):
                id = f"123456_{i}.random_alert_reviewed"
                super().insert_mock_review_segment(
                    id, five_days_ago_ts, five_days_ago_ts, SeverityEnum.alert
                )
                self._insert_user_review_status(id, reviewed=True)
            for i in range(10):
                id = f"123456_{i}.random_detection_not_reviewed"
                super().insert_mock_review_segment(
                    id, five_days_ago_ts, five_days_ago_ts, SeverityEnum.detection
                )
            for i in range(5):
                id = f"123456_{i}.random_detection_reviewed"
                super().insert_mock_review_segment(
                    id, five_days_ago_ts, five_days_ago_ts, SeverityEnum.detection
                )
                self._insert_user_review_status(id, reviewed=True)
            response = client.get("/review/summary")
            assert response.status_code == 200
            response_json = response.json()
            # e.g. '2024-11-19'
            five_days_ago_formatted = five_days_ago.strftime("%Y-%m-%d")
            expected_response = {
                "last24Hours": {
                    "reviewed_alert": None,
                    "reviewed_detection": None,
                    "total_alert": None,
                    "total_detection": None,
                },
                five_days_ago_formatted: {
                    "day": five_days_ago_formatted,
                    "reviewed_alert": 10,
                    "reviewed_detection": 5,
                    "total_alert": 20,
                    "total_detection": 15,
                },
            }
            self.assertEqual(response_json, expected_response)

    ####################################################################################################################
    ###################################  GET /review/distribution Endpoint   ###########################################
    ####################################################################################################################

    @staticmethod
    def _utc_ts(year, month, day, hour, minute=0) -> float:
        """Return the unix timestamp for a wall-clock UTC time."""
        return float(
            calendar.timegm(
                datetime(
                    year, month, day, hour, minute, tzinfo=timezone.utc
                ).timetuple()
            )
        )

    @staticmethod
    def _empty_distribution() -> dict[str, dict[str, int]]:
        return {f"{hour:02d}": {"alert": 0, "detection": 0} for hour in range(24)}

    def test_get_review_distribution_all_hours_present(self):
        """Every hour key 00..23 is present even with no data, each zeroed."""
        with AuthTestClient(self.app) as client:
            response = client.get("/review/distribution")
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 24
            assert response_json == self._empty_distribution()
            # spot check a couple of keys are zero buckets, not missing
            assert response_json["00"] == {"alert": 0, "detection": 0}
            assert response_json["23"] == {"alert": 0, "detection": 0}

    def test_get_review_distribution_happy_path(self):
        """Segments land in their hour bucket split by severity."""
        ts = self._utc_ts(2024, 1, 15, 13, 30)
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "alert1", ts, ts + 10, SeverityEnum.alert
            )
            super().insert_mock_review_segment(
                "alert2", ts + 20, ts + 30, SeverityEnum.alert
            )
            super().insert_mock_review_segment(
                "det1", ts + 40, ts + 50, SeverityEnum.detection
            )
            params = {
                "after": ts - 3600,
                "before": ts + 3600,
                "timezone": "utc",
            }
            response = client.get("/review/distribution", params=params)
            assert response.status_code == 200
            response_json = response.json()
            expected = self._empty_distribution()
            expected["13"] = {"alert": 2, "detection": 1}
            self.assertEqual(response_json, expected)

    def test_get_review_distribution_no_data_returns_zeros(self):
        """A window with no matching data is an all-zero 200, not 404/empty."""
        ts = self._utc_ts(2024, 1, 15, 13, 0)
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("alert1", ts, ts + 10)
            params = {
                "after": ts + 7200,
                "before": ts + 10800,
            }
            response = client.get("/review/distribution", params=params)
            assert response.status_code == 200
            self.assertEqual(response.json(), self._empty_distribution())

    def test_get_review_distribution_timezone_shifts_bucket(self):
        """The hour bucket follows the requested timezone, not raw UTC.

        02:30 UTC on a January day is 20:30 the previous day in
        America/Chicago (UTC-6, no DST in winter), so the segment moves from
        the "02" bucket to the "20" bucket.
        """
        ts = self._utc_ts(2024, 1, 15, 2, 30)
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "alert1", ts, ts + 10, SeverityEnum.alert
            )
            window = {"after": ts - 86400, "before": ts + 86400}

            utc_resp = client.get(
                "/review/distribution", params={**window, "timezone": "utc"}
            )
            assert utc_resp.status_code == 200
            assert utc_resp.json()["02"] == {"alert": 1, "detection": 0}
            assert utc_resp.json()["20"] == {"alert": 0, "detection": 0}

            chi_resp = client.get(
                "/review/distribution",
                params={**window, "timezone": "America/Chicago"},
            )
            assert chi_resp.status_code == 200
            assert chi_resp.json()["20"] == {"alert": 1, "detection": 0}
            assert chi_resp.json()["02"] == {"alert": 0, "detection": 0}

    def test_get_review_distribution_severity_filter(self):
        """severity restricts counts but both keys still appear per bucket."""
        ts = self._utc_ts(2024, 1, 15, 9, 0)
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "alert1", ts, ts + 10, SeverityEnum.alert
            )
            super().insert_mock_review_segment(
                "det1", ts + 20, ts + 30, SeverityEnum.detection
            )
            params = {
                "after": ts - 3600,
                "before": ts + 3600,
                "severity": "alert",
            }
            response = client.get("/review/distribution", params=params)
            assert response.status_code == 200
            bucket = response.json()["09"]
            # the other severity stays zero, both keys present
            assert bucket == {"alert": 1, "detection": 0}

    def test_get_review_distribution_label_filter(self):
        """Label any-match against the serialized objects/audio data."""
        ts = self._utc_ts(2024, 1, 15, 8, 0)
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "person1",
                ts,
                ts + 10,
                SeverityEnum.alert,
                data={"objects": ["person"]},
            )
            super().insert_mock_review_segment(
                "car1",
                ts + 20,
                ts + 30,
                SeverityEnum.alert,
                data={"objects": ["car"]},
            )
            params = {
                "after": ts - 3600,
                "before": ts + 3600,
                "labels": "person",
            }
            response = client.get("/review/distribution", params=params)
            assert response.status_code == 200
            expected = self._empty_distribution()
            expected["08"] = {"alert": 1, "detection": 0}
            self.assertEqual(response.json(), expected)

    def test_get_review_distribution_zone_filter(self):
        """Zone any-match against the serialized zones data."""
        ts = self._utc_ts(2024, 1, 15, 7, 0)
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "front",
                ts,
                ts + 10,
                SeverityEnum.alert,
                data={"zones": ["front_yard"]},
            )
            super().insert_mock_review_segment(
                "back",
                ts + 20,
                ts + 30,
                SeverityEnum.alert,
                data={"zones": ["back_yard"]},
            )
            params = {
                "after": ts - 3600,
                "before": ts + 3600,
                "zones": "front_yard",
            }
            response = client.get("/review/distribution", params=params)
            assert response.status_code == 200
            expected = self._empty_distribution()
            expected["07"] = {"alert": 1, "detection": 0}
            self.assertEqual(response.json(), expected)

    def test_get_review_distribution_camera_scoping(self):
        """Endpoint 1 is scoped to the caller's allowed cameras."""
        ts = self._utc_ts(2024, 1, 15, 10, 0)

        async def only_front(request: Request):
            return ["front_door"]

        self.app.dependency_overrides[get_allowed_cameras_for_filter] = only_front

        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "front", ts, ts + 10, SeverityEnum.alert, camera="front_door"
            )
            super().insert_mock_review_segment(
                "side", ts + 20, ts + 30, SeverityEnum.alert, camera="side_yard"
            )
            params = {"after": ts - 3600, "before": ts + 3600}
            response = client.get("/review/distribution", params=params)
            assert response.status_code == 200
            # only the allowed camera's segment is counted
            assert response.json()["10"] == {"alert": 1, "detection": 0}

    def test_get_review_distribution_empty_intersection_is_zeroed(self):
        """Requesting a camera the caller cannot see yields all zeros."""
        ts = self._utc_ts(2024, 1, 15, 10, 0)

        async def only_front(request: Request):
            return ["front_door"]

        self.app.dependency_overrides[get_allowed_cameras_for_filter] = only_front

        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "front", ts, ts + 10, SeverityEnum.alert, camera="front_door"
            )
            params = {
                "after": ts - 3600,
                "before": ts + 3600,
                "cameras": "side_yard",
            }
            response = client.get("/review/distribution", params=params)
            assert response.status_code == 200
            # empty intersection must not silently fall back to all cameras
            self.assertEqual(response.json(), self._empty_distribution())

    ####################################################################################################################
    ###################################  GET /review/distribution/all Endpoint   #######################################
    ####################################################################################################################

    def test_get_review_distribution_all_spans_all_cameras(self):
        """Admin endpoint counts every camera, not just the allowed set."""
        ts = self._utc_ts(2024, 1, 15, 11, 0)

        # second configured camera so "all cameras" has something to span
        self.app = self._create_two_camera_app()

        async def only_front(request: Request):
            return ["front_door"]

        self.app.dependency_overrides[get_allowed_cameras_for_filter] = only_front

        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment(
                "front", ts, ts + 10, SeverityEnum.alert, camera="front_door"
            )
            super().insert_mock_review_segment(
                "side", ts + 20, ts + 30, SeverityEnum.detection, camera="side_yard"
            )
            params = {"after": ts - 3600, "before": ts + 3600}
            response = client.get(
                "/review/distribution/all",
                params=params,
                headers={"remote-role": "admin"},
            )
            assert response.status_code == 200
            # both cameras are spanned despite the per-user scope being front only
            assert response.json()["11"] == {"alert": 1, "detection": 1}

    def test_get_review_distribution_all_rejects_non_admin(self):
        """A viewer calling the admin endpoint gets the standard forbidden."""
        with AuthTestClient(self.app) as client:
            response = client.get(
                "/review/distribution/all",
                headers={"remote-role": "viewer"},
            )
            assert response.status_code == 403

    ####################################################################################################################
    ###################################  POST reviews/viewed Endpoint   ################################################
    ####################################################################################################################

    def test_post_reviews_viewed_no_body(self):
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("123456.random")
            response = client.post("/reviews/viewed")
            # Missing ids
            assert response.status_code == 422

    def test_post_reviews_viewed_no_body_ids(self):
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("123456.random")
            body = {"ids": [""]}
            response = client.post("/reviews/viewed", json=body)
            # Missing ids
            assert response.status_code == 422

    def test_post_reviews_viewed_non_existent_id(self):
        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id)
            body = {"ids": ["1"]}
            response = client.post("/reviews/viewed", json=body)
            assert response.status_code == 200
            response = response.json()
            assert response["success"] == True
            assert response["message"] == "Marked multiple items as reviewed"
            # Verify that in DB the review segment was not changed
            with self.assertRaises(DoesNotExist):
                UserReviewStatus.get(
                    UserReviewStatus.user_id == self.user_id,
                    UserReviewStatus.review_segment == "1",
                )

    def test_post_reviews_viewed(self):
        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id)
            body = {"ids": [id]}
            response = client.post("/reviews/viewed", json=body)
            assert response.status_code == 200
            response_json = response.json()
            assert response_json["success"] == True
            assert response_json["message"] == "Marked multiple items as reviewed"
            # Verify UserReviewStatus was created
            user_review = UserReviewStatus.get(
                UserReviewStatus.user_id == self.user_id,
                UserReviewStatus.review_segment == id,
            )
            assert user_review.has_been_reviewed == True

    ####################################################################################################################
    ###################################  POST reviews/delete Endpoint   ################################################
    ####################################################################################################################
    def test_post_reviews_delete_no_body(self):
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("123456.random")
            response = client.post("/reviews/delete", headers={"remote-role": "admin"})
            # Missing ids
            assert response.status_code == 422

    def test_post_reviews_delete_no_body_ids(self):
        with AuthTestClient(self.app) as client:
            super().insert_mock_review_segment("123456.random")
            body = {"ids": [""]}
            response = client.post(
                "/reviews/delete", json=body, headers={"remote-role": "admin"}
            )
            # Missing ids
            assert response.status_code == 422

    def test_post_reviews_delete_non_existent_id(self):
        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id)
            body = {"ids": ["1"]}
            response = client.post(
                "/reviews/delete", json=body, headers={"remote-role": "admin"}
            )
            assert response.status_code == 200
            response_json = response.json()
            assert response_json["success"] == True
            assert response_json["message"] == "Deleted review items."
            # Verify that in DB the review segment was not deleted
            review_ids_in_db_after = self._get_reviews([id])
            assert len(review_ids_in_db_after) == 1
            assert review_ids_in_db_after[0].id == id

    def test_post_reviews_delete(self):
        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id)
            body = {"ids": [id]}
            response = client.post(
                "/reviews/delete", json=body, headers={"remote-role": "admin"}
            )
            assert response.status_code == 200
            response_json = response.json()
            assert response_json["success"] == True
            assert response_json["message"] == "Deleted review items."
            # Verify that in DB the review segment was deleted
            review_ids_in_db_after = self._get_reviews([id])
            assert len(review_ids_in_db_after) == 0

    def test_post_reviews_delete_many(self):
        with AuthTestClient(self.app) as client:
            ids = ["123456.random", "654321.random"]
            for id in ids:
                super().insert_mock_review_segment(id)
                super().insert_mock_recording(id)

            review_ids_in_db_before = self._get_reviews(ids)
            recordings_ids_in_db_before = self._get_recordings(ids)
            assert len(review_ids_in_db_before) == 2
            assert len(recordings_ids_in_db_before) == 2

            body = {"ids": ids}
            response = client.post(
                "/reviews/delete", json=body, headers={"remote-role": "admin"}
            )
            assert response.status_code == 200
            response_json = response.json()
            assert response_json["success"] == True
            assert response_json["message"] == "Deleted review items."

            # Verify that in DB all review segments and recordings that were passed were deleted
            review_ids_in_db_after = self._get_reviews(ids)
            recording_ids_in_db_after = self._get_recordings(ids)
            assert len(review_ids_in_db_after) == 0
            assert len(recording_ids_in_db_after) == 0

    ####################################################################################################################
    ###################################  GET /review/activity/motion Endpoint   ########################################
    ####################################################################################################################
    def test_review_activity_motion_no_data_for_time_range(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            params = {
                "after": now,
                "before": now + 3,
            }
            response = client.get("/review/activity/motion", params=params)
            assert response.status_code == 200
            response_json = response.json()
            assert len(response_json) == 0

    def test_review_activity_motion(self):
        now = int(datetime.now().timestamp())

        with AuthTestClient(self.app) as client:
            one_m = int((datetime.now() + timedelta(minutes=1)).timestamp())
            id = "123456.random"
            id2 = "123451.random"
            super().insert_mock_recording(id, now + 1, now + 2, motion=101)
            super().insert_mock_recording(id2, one_m + 1, one_m + 2, motion=200)
            params = {
                "after": now,
                "before": one_m + 3,
                "scale": 1,
            }
            response = client.get("/review/activity/motion", params=params)
            assert response.status_code == 200
            response_json = response.json()
            # Only buckets with an actual recording are returned. Empty
            # gap-fill buckets between the two recordings are dropped.
            assert len(response_json) == 2
            self.assertDictEqual(
                {"motion": 50.5, "camera": "front_door", "start_time": now + 1},
                response_json[0],
            )
            self.assertDictEqual(
                {"motion": 100.0, "camera": "front_door", "start_time": one_m + 1},
                response_json[1],
            )

    ####################################################################################################################
    ###################################  GET /review/event/{event_id} Endpoint   #######################################
    ####################################################################################################################
    def test_review_event_not_found(self):
        with AuthTestClient(self.app) as client:
            response = client.get("/review/event/123456.random")
            assert response.status_code == 404
            response_json = response.json()
            self.assertDictEqual(
                {"success": False, "message": "Review item not found"},
                response_json,
            )

    def test_review_event_not_found_in_data(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            id = "123456.random"
            super().insert_mock_review_segment(id, now + 1, now + 2)
            response = client.get(f"/review/event/{id}")
            assert response.status_code == 404
            response_json = response.json()
            self.assertDictEqual(
                {"success": False, "message": "Review item not found"},
                response_json,
            )

    def test_review_get_specific_event(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            event_id = "123456.event.random"
            super().insert_mock_event(event_id)
            review_id = "123456.review.random"
            super().insert_mock_review_segment(
                review_id, now + 1, now + 2, data={"detections": {"event_id": event_id}}
            )
            response = client.get(f"/review/event/{event_id}")
            assert response.status_code == 200
            response_json = response.json()
            self.assertDictEqual(
                {
                    "id": review_id,
                    "camera": "front_door",
                    "start_time": now + 1,
                    "end_time": now + 2,
                    "severity": "alert",
                    "thumb_path": "False",
                    "data": {"detections": {"event_id": event_id}},
                },
                response_json,
            )

    ####################################################################################################################
    ###################################  GET /review/{review_id} Endpoint   #######################################
    ####################################################################################################################
    def test_review_not_found(self):
        with AuthTestClient(self.app) as client:
            response = client.get("/review/123456.random")
            assert response.status_code == 404
            response_json = response.json()
            self.assertDictEqual(
                {"success": False, "message": "Review item not found"},
                response_json,
            )

    def test_get_review(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            review_id = "123456.review.random"
            super().insert_mock_review_segment(review_id, now + 1, now + 2)
            response = client.get(f"/review/{review_id}")
            assert response.status_code == 200
            response_json = response.json()
            self.assertDictEqual(
                {
                    "id": review_id,
                    "camera": "front_door",
                    "start_time": now + 1,
                    "end_time": now + 2,
                    "severity": "alert",
                    "thumb_path": "False",
                    "data": {},
                },
                response_json,
            )

    ####################################################################################################################
    ###################################  DELETE /review/{review_id}/viewed Endpoint   ##################################
    ####################################################################################################################

    def test_delete_review_viewed_review_not_found(self):
        with AuthTestClient(self.app) as client:
            review_id = "123456.random"
            response = client.delete(f"/review/{review_id}/viewed")
            assert response.status_code == 404
            response_json = response.json()
            self.assertDictEqual(
                {"success": False, "message": f"Review {review_id} not found"},
                response_json,
            )

    def test_delete_review_viewed(self):
        now = datetime.now().timestamp()

        with AuthTestClient(self.app) as client:
            review_id = "123456.review.random"
            super().insert_mock_review_segment(review_id, now + 1, now + 2)
            self._insert_user_review_status(review_id, reviewed=True)
            # Verify it’s reviewed before
            response = client.get(f"/review/{review_id}")

            response = client.delete(f"/review/{review_id}/viewed")
            assert response.status_code == 200
            response_json = response.json()
            self.assertDictEqual(
                {"success": True, "message": f"Set Review {review_id} as not viewed"},
                response_json,
            )

            # Verify it’s unreviewed after
            with self.assertRaises(DoesNotExist):
                UserReviewStatus.get(
                    UserReviewStatus.user_id == self.user_id,
                    UserReviewStatus.review_segment == review_id,
                )
