
import pytest
from bson import ObjectId
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.services import application_service


# TEST 1: Reject an application if the seeker has already applied.
@pytest.mark.asyncio
async def test_duplicate_application_is_rejected(monkeypatch):
    # ARRANGE
    job_id = ObjectId()
    seeker = {"_id": ObjectId()}

    fake_db = MagicMock()

    # The job exists and is active.
    fake_db.jobs.find_one = AsyncMock(
        return_value={"_id": job_id, "is_active": True}
    )

    # The seeker has already applied.
    fake_db.applications.find_one = AsyncMock(
        return_value={
            "job_id": job_id,
            "user_id": seeker["_id"],
        }
    )

    fake_db.applications.insert_one = AsyncMock()

    monkeypatch.setattr(application_service, "database", fake_db)

    # ACT
    with pytest.raises(HTTPException) as exc_info:
        await application_service.apply_for_job(str(job_id), seeker)

    # ASSERT
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "You have already applied for this job"

    # No new application should be inserted.
    fake_db.applications.insert_one.assert_not_awaited()


# TEST 2: Reject an application when the job does not exist.
@pytest.mark.asyncio
async def test_missing_job_is_rejected(monkeypatch):
    # ARRANGE
    job_id = ObjectId()
    seeker = {"_id": ObjectId()}

    fake_db = MagicMock()

    # The job cannot be found.
    fake_db.jobs.find_one = AsyncMock(return_value=None)

    monkeypatch.setattr(application_service, "database", fake_db)

    # ACT
    with pytest.raises(HTTPException) as exc_info:
        await application_service.apply_for_job(str(job_id), seeker)

    # ASSERT
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Job not found"

    # The service must stop before checking or inserting applications.
    fake_db.applications.find_one.assert_not_called()
    fake_db.applications.insert_one.assert_not_called()


# TEST 3: Successfully create a new job application.
@pytest.mark.asyncio
async def test_successful_job_application(monkeypatch):
    # ARRANGE
    job_id = ObjectId()
    seeker = {"_id": ObjectId()}
    application_id = ObjectId()

    fake_db = MagicMock()

    # The job exists and is active.
    fake_db.jobs.find_one = AsyncMock(
        return_value={"_id": job_id, "is_active": True}
    )

    # The seeker has not previously applied.
    fake_db.applications.find_one = AsyncMock(return_value=None)

    # Simulate a successful MongoDB insertion.
    fake_db.applications.insert_one = AsyncMock(
        return_value=SimpleNamespace(inserted_id=application_id)
    )

    monkeypatch.setattr(application_service, "database", fake_db)

    # ACT
    result = await application_service.apply_for_job(str(job_id), seeker)

    # ASSERT: Verify insertion happened once.
    fake_db.applications.insert_one.assert_awaited_once()

    # Verify the formatted response.
    assert result["id"] == str(application_id)
    assert result["job_id"] == str(job_id)
    assert result["user_id"] == str(seeker["_id"])
    assert result["status"] == "pending"

    # Verify the data supplied to the database.
    inserted_application = (
        fake_db.applications.insert_one.await_args.args[0]
    )

    assert inserted_application["job_id"] == job_id
    assert inserted_application["user_id"] == seeker["_id"]
    assert inserted_application["status"] == "pending"


# TEST 4: Handle MongoDB's duplicate-key insertion error.
@pytest.mark.asyncio
async def test_duplicate_key_error_is_handled(monkeypatch):
    # ARRANGE
    job_id = ObjectId()
    seeker = {"_id": ObjectId()}

    fake_db = MagicMock()

    # The job exists and is active.
    fake_db.jobs.find_one = AsyncMock(
        return_value={"_id": job_id, "is_active": True}
    )

    # No application is found during the initial check.
    fake_db.applications.find_one = AsyncMock(return_value=None)

    # Simulate MongoDB rejecting a duplicate insertion.
    fake_db.applications.insert_one = AsyncMock(
        side_effect=DuplicateKeyError("E11000 duplicate key error")
    )

    monkeypatch.setattr(application_service, "database", fake_db)

    # ACT
    with pytest.raises(HTTPException) as exc_info:
        await application_service.apply_for_job(str(job_id), seeker)

    # ASSERT
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "You have already applied for this job"

    # Insertion must have been attempted before the error occurred.
    fake_db.applications.insert_one.assert_awaited_once()
