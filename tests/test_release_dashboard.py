import sqlite3
from contextlib import closing
from pathlib import Path

from automaintainer.webhook_analysis import dashboard_rows


def test_history_with_and_without_job_details(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TABLE webhook_analysis(delivery,number,state,model,classification,decision,tokens,created)"
        )
        db.execute("INSERT INTO webhook_analysis VALUES('a',7,'QUEUED',NULL,NULL,NULL,0,1)")
        db.commit()
        (old,) = dashboard_rows(path)
        assert old["state"] == "LEGACY" and old["attempts"] == 0 and old["kind"] is None
        db.execute("CREATE TABLE webhook_jobs(delivery,head,attempts,conclusion)")
        db.execute("INSERT INTO webhook_jobs VALUES('a','abc',1,NULL)")
        db.commit()
        (new,) = dashboard_rows(path)
        assert new["state"] == "QUEUED" and new["kind"] == "PR" and new["attempts"] == 1
        assert new["id"] == old["id"] and new["number"] == 7
