"""Tests for the MQTT publisher module."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from vulcan_notify.db import Database
from vulcan_notify.differ import Change
from vulcan_notify.models import AttendanceEntry, Exam, Grade, Homework, Message, Student
from vulcan_notify.mqtt import (
    build_message_payload,
    build_payload,
    build_status_payload,
    publish_changes,
    status_topic,
    topic_for,
)
from vulcan_notify.sync import FullSyncResult, SyncResult

STUDENT = Student(
    key="KEY1",
    name="Kacper",
    class_name="3A",
    school="Szkola",
    diary_id=1001,
    mailbox_key="aaa",
)

GRADE = Grade(
    column_id=100,
    value="4+",
    date="07.04.2026",
    subject="Matematyka",
    column_name="Sprawdzian",
    category="Biezace",
    weight=3,
    teacher="Kowalska A.",
    changed_since_login=False,
)

ATTENDANCE = AttendanceEntry(
    lesson_number=3,
    category=2,
    date="2026-04-07",
    subject="Fizyka",
    teacher="Nowak B.",
    time_from="10:00",
    time_to="10:45",
)

EXAM = Exam(
    id=200,
    date="2026-04-15",
    subject="Historia",
    type=1,
    description="Rozdzial 5",
    teacher="Wisniewska C.",
)

HOMEWORK = Homework(
    id=300,
    date="2026-04-10",
    subject="Chemia",
    content="Zadania 1-5 str. 42",
    teacher="Zielinski D.",
)


def _make_change(item_type: str, raw: object, change_type: str = "new", **kwargs) -> Change:
    return Change(
        change_type=change_type,
        item_type=item_type,
        student_name="Kacper",
        title="test",
        body="test",
        raw=raw,
        **kwargs,
    )


# ── topic_for ────────────────────────────────────────────────────


def test_topic_for_new_grade() -> None:
    change = _make_change("grade", GRADE)
    assert topic_for(change) == "school/kacper/grades/new"


def test_topic_for_updated_grade() -> None:
    change = _make_change("grade", GRADE, change_type="updated")
    assert topic_for(change) == "school/kacper/grades/updated"


def test_topic_for_attendance() -> None:
    change = _make_change("attendance", ATTENDANCE)
    assert topic_for(change) == "school/kacper/attendance/alert"


def test_topic_for_exam() -> None:
    change = _make_change("exam", EXAM)
    assert topic_for(change) == "school/kacper/exams/new"


def test_topic_for_homework() -> None:
    change = _make_change("homework", HOMEWORK)
    assert topic_for(change) == "school/kacper/homework/new"


# ── build_payload ────────────────────────────────────────────────


def test_build_payload_new_grade() -> None:
    change = _make_change("grade", GRADE)
    payload = build_payload(change)

    assert payload["student"] == "Kacper"
    assert payload["title"] == "test"
    assert payload["message"] == "test"
    assert payload["subject"] == "Matematyka"
    assert payload["value"] == "4+"
    assert payload["category"] == "Sprawdzian"
    assert payload["weight"] == 3
    assert payload["teacher"] == "Kowalska A."
    assert payload["date"] == "07.04.2026"
    assert "timestamp" in payload
    assert "old_value" not in payload


def test_build_payload_updated_grade() -> None:
    change = _make_change("grade", GRADE, change_type="updated", old_value="3")
    payload = build_payload(change)

    assert payload["value"] == "4+"
    assert payload["old_value"] == "3"


def test_build_payload_attendance() -> None:
    change = _make_change("attendance", ATTENDANCE)
    payload = build_payload(change)

    assert payload["student"] == "Kacper"
    assert payload["category"] == "absent"
    assert payload["date"] == "2026-04-07"
    assert payload["lesson_number"] == 3
    assert payload["subject"] == "Fizyka"
    assert payload["teacher"] == "Nowak B."


def test_build_payload_exam() -> None:
    change = _make_change("exam", EXAM)
    payload = build_payload(change)

    assert payload["student"] == "Kacper"
    assert payload["subject"] == "Historia"
    assert payload["type"] == "test"
    assert payload["date"] == "2026-04-15"
    assert payload["description"] == "Rozdzial 5"
    assert payload["teacher"] == "Wisniewska C."


def test_build_payload_homework() -> None:
    change = _make_change("homework", HOMEWORK)
    payload = build_payload(change)

    assert payload["student"] == "Kacper"
    assert payload["subject"] == "Chemia"
    assert payload["date"] == "2026-04-10"
    assert payload["content"] == "Zadania 1-5 str. 42"
    assert payload["teacher"] == "Zielinski D."


def test_build_payload_no_raw_still_has_title_message() -> None:
    change = Change(
        change_type="new",
        item_type="grade",
        student_name="Kacper",
        title="Test title",
        body="Test body",
    )
    payload = build_payload(change)

    assert payload["title"] == "Test title"
    assert payload["message"] == "Test body"


def test_build_payload_applies_display_name_map() -> None:
    change = Change(
        change_type="new",
        item_type="homework",
        student_name="Helena Nowak",
        title="HW: Plastyka",
        body="Due: Mon, Apr 27",
    )
    with patch.dict(
        "vulcan_notify.mqtt.settings.display_name_map",
        {"Helena Nowak": "Hela"},
        clear=True,
    ):
        payload = build_payload(change)

    assert payload["student"] == "Hela"


# ── build_message_payload ────────────────────────────────────────


def test_build_message_payload() -> None:
    msg = Message(
        id=500,
        api_global_key="abc-123",
        sender="Kowalska A.",
        subject="Informacja",
        date="2026-04-07",
        mailbox="Kacper",
        has_attachments=False,
        is_read=False,
    )
    payload = build_message_payload(msg)

    assert payload["title"] == "Msg: Kowalska A."
    assert payload["message"] == "Informacja"
    assert payload["sender"] == "Kowalska A."
    assert payload["subject"] == "Informacja"
    assert payload["date"] == "2026-04-07"
    assert payload["mailbox"] == "Kacper"
    assert payload["has_attachments"] is False
    assert payload["body"] == ""
    assert "timestamp" in payload


def test_build_message_payload_includes_body_preview() -> None:
    msg = Message(
        id=501,
        api_global_key="abc-123",
        sender="Kowalska A.",
        subject="Informacja",
        date="2026-04-07",
        mailbox="Kacper",
        has_attachments=False,
        is_read=False,
        content="<p>Hello <b>parents</b>,</p><br/>Please remember the trip tomorrow.",
    )
    payload = build_message_payload(msg)

    assert payload["body"] == "Hello parents,\nPlease remember the trip tomorrow."
    message_text = str(payload["message"])
    assert message_text.startswith("Informacja")
    assert "Hello parents,\nPlease remember the trip tomorrow." in message_text


def test_build_message_payload_truncates_long_body() -> None:
    long_body = "a" * 500
    msg = Message(
        id=502,
        api_global_key="abc-123",
        sender="Kowalska A.",
        subject="Informacja",
        date="2026-04-07",
        mailbox="Kacper",
        has_attachments=False,
        is_read=False,
        content=long_body,
    )
    payload = build_message_payload(msg)

    assert payload["body"] == long_body  # full text preserved on the `body` field
    message_text = str(payload["message"])
    preview_segment = message_text.split("\n\n", 1)[1]
    # Preview should be 200 chars + ellipsis marker
    assert preview_segment.rstrip("…") == "a" * 200
    assert preview_segment.endswith("…")


# ── publish_changes ──────────────────────────────────────────────


async def test_publish_skipped_when_disabled(db: Database) -> None:
    result = FullSyncResult(student_results=[])
    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_enabled = False
        with patch("vulcan_notify.mqtt.aiomqtt.Client") as mock_client:
            await publish_changes(result, db)
            mock_client.assert_not_called()


async def test_publish_status_heartbeat_even_without_changes(db: Database) -> None:
    """With no changes and empty outbox, we still publish the retained heartbeat."""
    result = FullSyncResult(student_results=[SyncResult(student=STUDENT)])

    mock_client_instance = AsyncMock()
    mock_client_ctx = AsyncMock()
    mock_client_ctx.__aenter__ = AsyncMock(return_value=mock_client_instance)
    mock_client_ctx.__aexit__ = AsyncMock(return_value=False)

    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_enabled = True
        mock_settings.mqtt_broker = "localhost"
        mock_settings.mqtt_port = 1883
        mock_settings.mqtt_username = None
        mock_settings.mqtt_password = None
        mock_settings.mqtt_topic_prefix = "school"
        mock_settings.mqtt_status_suffix = "status"
        with patch("vulcan_notify.mqtt.aiomqtt.Client", return_value=mock_client_ctx):
            await publish_changes(result, db)

    mock_client_instance.publish.assert_called_once()
    args, kwargs = mock_client_instance.publish.call_args
    assert args[0] == "school/status"
    assert kwargs.get("retain") is True
    assert kwargs.get("qos") == 1


async def test_publish_sends_changes(db: Database) -> None:
    grade_change = _make_change("grade", GRADE)
    sr = SyncResult(student=STUDENT, new_grades=[grade_change])
    result = FullSyncResult(student_results=[sr])

    mock_client_instance = AsyncMock()
    mock_client_ctx = AsyncMock()
    mock_client_ctx.__aenter__ = AsyncMock(return_value=mock_client_instance)
    mock_client_ctx.__aexit__ = AsyncMock(return_value=False)

    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_enabled = True
        mock_settings.mqtt_broker = "localhost"
        mock_settings.mqtt_port = 1883
        mock_settings.mqtt_username = None
        mock_settings.mqtt_password = None
        mock_settings.mqtt_topic_prefix = "school"
        mock_settings.mqtt_status_suffix = "status"
        mock_settings.display_name_map = {}
        with patch("vulcan_notify.mqtt.aiomqtt.Client", return_value=mock_client_ctx):
            await publish_changes(result, db)

    # Change + heartbeat
    assert mock_client_instance.publish.call_count == 2
    topics = [c.args[0] for c in mock_client_instance.publish.call_args_list]
    assert topics == ["school/kacper/grades/new", "school/status"]
    # Change events need the broker's ack before the outbox row is cleared
    assert mock_client_instance.publish.call_args_list[0].kwargs.get("qos") == 1
    # Outbox drained on success
    assert await db.list_mqtt_outbox() == []


async def test_publish_skips_first_sync(db: Database) -> None:
    grade_change = _make_change("grade", GRADE)
    sr = SyncResult(student=STUDENT, new_grades=[grade_change], is_first_sync=True)
    result = FullSyncResult(student_results=[sr])

    mock_client_instance = AsyncMock()
    mock_client_ctx = AsyncMock()
    mock_client_ctx.__aenter__ = AsyncMock(return_value=mock_client_instance)
    mock_client_ctx.__aexit__ = AsyncMock(return_value=False)

    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_enabled = True
        mock_settings.mqtt_broker = "localhost"
        mock_settings.mqtt_port = 1883
        mock_settings.mqtt_username = None
        mock_settings.mqtt_password = None
        mock_settings.mqtt_topic_prefix = "school"
        mock_settings.mqtt_status_suffix = "status"
        with patch("vulcan_notify.mqtt.aiomqtt.Client", return_value=mock_client_ctx):
            await publish_changes(result, db)

    # First sync skips change publishes but still emits heartbeat
    mock_client_instance.publish.assert_called_once()
    assert mock_client_instance.publish.call_args.args[0] == "school/status"


def test_build_status_payload_shape() -> None:
    payload = build_status_payload(outbox_pending=3)
    assert payload["state"] == "online"
    assert payload["outbox_pending"] == 3
    assert isinstance(payload["ts"], str)
    assert isinstance(payload["version"], str)


def test_status_topic_uses_prefix_and_suffix() -> None:
    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_topic_prefix = "school"
        mock_settings.mqtt_status_suffix = "status"
        assert status_topic() == "school/status"


async def test_drain_outbox_sets_lwt(db: Database) -> None:
    """LWT is wired so the broker publishes offline on ungraceful disconnect."""
    from vulcan_notify.mqtt import drain_outbox

    mock_client_instance = AsyncMock()
    mock_client_ctx = AsyncMock()
    mock_client_ctx.__aenter__ = AsyncMock(return_value=mock_client_instance)
    mock_client_ctx.__aexit__ = AsyncMock(return_value=False)

    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_enabled = True
        mock_settings.mqtt_broker = "localhost"
        mock_settings.mqtt_port = 1883
        mock_settings.mqtt_username = None
        mock_settings.mqtt_password = None
        mock_settings.mqtt_topic_prefix = "school"
        mock_settings.mqtt_status_suffix = "status"
        with patch(
            "vulcan_notify.mqtt.aiomqtt.Client", return_value=mock_client_ctx
        ) as mock_client:
            await drain_outbox(db)

    will = mock_client.call_args.kwargs["will"]
    assert will.topic == "school/status"
    assert will.retain is True
    assert will.qos == 1
    assert will.payload == b'{"state":"offline"}'


async def test_publish_retains_on_failure(db: Database) -> None:
    """Connection failure leaves items in the outbox for the next sync."""
    grade_change = _make_change("grade", GRADE)
    sr = SyncResult(student=STUDENT, new_grades=[grade_change])
    result = FullSyncResult(student_results=[sr])

    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_enabled = True
        mock_settings.mqtt_broker = "unreachable"
        mock_settings.mqtt_port = 1883
        mock_settings.mqtt_username = None
        mock_settings.mqtt_password = None
        mock_settings.mqtt_topic_prefix = "school"
        mock_settings.display_name_map = {}
        with patch("vulcan_notify.mqtt.aiomqtt.Client", side_effect=OSError("Connection refused")):
            await publish_changes(result, db)

    pending = await db.list_mqtt_outbox()
    assert len(pending) == 1
    assert pending[0]["topic"] == "school/kacper/grades/new"
    assert pending[0]["attempts"] == 1


async def test_outbox_drains_on_retry(db: Database) -> None:
    """Items enqueued by a failed run get published on the next successful run."""
    await db.enqueue_mqtt("school/kacper/grades/new", '{"title":"pending"}')
    await db.commit()

    mock_client_instance = AsyncMock()
    mock_client_ctx = AsyncMock()
    mock_client_ctx.__aenter__ = AsyncMock(return_value=mock_client_instance)
    mock_client_ctx.__aexit__ = AsyncMock(return_value=False)

    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_enabled = True
        mock_settings.mqtt_broker = "localhost"
        mock_settings.mqtt_port = 1883
        mock_settings.mqtt_username = None
        mock_settings.mqtt_password = None
        mock_settings.mqtt_topic_prefix = "school"
        mock_settings.mqtt_status_suffix = "status"
        with patch("vulcan_notify.mqtt.aiomqtt.Client", return_value=mock_client_ctx):
            # No new changes this cycle; drain alone should deliver the pending one
            empty_result = FullSyncResult(student_results=[SyncResult(student=STUDENT)])
            await publish_changes(empty_result, db)

    # Pending outbox item + heartbeat
    assert mock_client_instance.publish.call_count == 2
    first_call = mock_client_instance.publish.call_args_list[0]
    assert first_call.args == ("school/kacper/grades/new", '{"title":"pending"}')
    assert mock_client_instance.publish.call_args_list[1].args[0] == "school/status"
    assert await db.list_mqtt_outbox() == []


async def _enqueued(result: FullSyncResult, db: Database) -> list[tuple[str, dict]]:
    import json

    from vulcan_notify.mqtt import enqueue_changes

    with patch("vulcan_notify.mqtt.settings") as mock_settings:
        mock_settings.mqtt_enabled = True
        mock_settings.mqtt_topic_prefix = "school"
        mock_settings.display_name_map = {}
        await enqueue_changes(result, db)
    return [(str(r["topic"]), json.loads(str(r["payload"]))) for r in await db.list_mqtt_outbox()]


async def test_shared_day_off_published_once_for_both_students(db: Database) -> None:
    from vulcan_notify.models import DayOff

    other = Student(
        key="KEY2", name="Ola", class_name="5B", school="Szkola", diary_id=1002, mailbox_key="b"
    )
    day = DayOff("Dzien dyrektorski", "2026-11-10T00:00:00", "2026-11-10T00:00:00")

    def change(student: Student) -> Change:
        return Change("new", "day_off", student.name, "Day off: Dzien dyrektorski", "Tue", raw=day)

    result = FullSyncResult(
        student_results=[
            SyncResult(student=STUDENT, new_days_off=[change(STUDENT)]),
            SyncResult(student=other, new_days_off=[change(other)]),
        ]
    )
    rows = await _enqueued(result, db)
    assert [t for t, _ in rows] == ["school/all/days_off/new"]
    assert rows[0][1]["student"] == "Kacper & Ola"
    assert rows[0][1]["name"] == "Dzien dyrektorski"


async def test_day_off_for_one_student_stays_per_student(db: Database) -> None:
    from vulcan_notify.models import DayOff

    day = DayOff("Ferie", "2027-01-19T00:00:00", "2027-02-01T00:00:00")
    sr = SyncResult(
        student=STUDENT,
        new_days_off=[Change("new", "day_off", STUDENT.name, "Day off: Ferie", "x", raw=day)],
    )
    rows = await _enqueued(FullSyncResult(student_results=[sr]), db)
    assert [t for t, _ in rows] == ["school/kacper/days_off/new"]


async def test_remark_topic(db: Database) -> None:
    from vulcan_notify.models import FeedItem

    item = FeedItem("remark", "1", "Brak stroju", "Nowak A.", "2026-10-01", "{}")
    sr = SyncResult(
        student=STUDENT,
        new_remarks=[Change("new", "remark", STUDENT.name, "New remark", "x", raw=item)],
    )
    rows = await _enqueued(FullSyncResult(student_results=[sr]), db)
    assert rows[0][0] == "school/kacper/remarks/new"
    assert rows[0][1]["text"] == "Brak stroju"


async def test_drift_published_on_four_level_system_topic(db: Database) -> None:
    from vulcan_notify.drift import Drift

    drifts = [Drift("uczen:Oceny", "missing", "$.ocenyPrzedmioty[].wpis", "key no longer returned")]
    rows = await _enqueued(FullSyncResult(student_results=[], drifts=drifts), db)
    assert len(rows) == 1
    topic, payload = rows[0]
    assert topic == "school/system/api/drift"
    assert topic.count("/") == 3  # matches HA's school/+/+/+ push automation
    assert "student" not in payload
    assert payload["title"] == "eduVulcan API changed"
    assert payload["drifts"][0]["kind"] == "missing"
