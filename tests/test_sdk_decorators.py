import pytest

from src.sdk.decorators import task


async def sample_task():
    return "done"


def test_task_decorator_rejects_zero_timeout():
    with pytest.raises(ValueError, match="positive number"):
        task(timeout=0)(sample_task)


def test_task_decorator_rejects_negative_timeout():
    with pytest.raises(ValueError, match="positive number"):
        task(timeout=-1)(sample_task)


def test_task_decorator_rejects_non_numeric_timeout():
    with pytest.raises(ValueError, match="positive number"):
        task(timeout="soon")(sample_task)


def test_task_decorator_accepts_positive_timeout():
    decorated = task(timeout=1.5)(sample_task)

    assert decorated.__task_config__["timeout"] == 1.5
