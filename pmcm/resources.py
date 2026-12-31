"""On-demand local resource and context usage reporting."""

import os
import platform
import shutil

from .context import Context
from .projects import Projects
from .util import checked_path, integer


class Resources:
    def __init__(self, store):
        self.store = store

    def configure(self, selector, *, disk_free_min=0, database_max=0, rss_max=0):
        limits = {"disk_free_min": disk_free_min, "database_max": database_max, "rss_max": rss_max}
        for label, value in limits.items():
            integer(value, label, 0, 1 << 50)
        Projects(self.store).configure(selector, "resources", limits)
        return limits

    def status(self, selector):
        project = Projects(self.store).get(selector)
        warnings = []
        limits = project["settings"].get("resources", {})
        disk = shutil.disk_usage(checked_path(project["root"]))
        data_bytes = self.store.path.stat().st_size
        try:
            import resource
            peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if platform.system() != "Darwin":
                peak_rss *= 1024
        except (ImportError, OSError):
            peak_rss = None
            warnings.append("Process peak memory is unavailable on this platform.")
        with self.store.transaction() as db:
            project_bytes = sum(row[0] for row in db.execute(
                """SELECT coalesce(sum(length(cast(title AS BLOB)) + length(cast(body AS BLOB))
                           + length(cast(metadata AS BLOB))), 0) FROM records WHERE project_id = ?
                   UNION ALL SELECT coalesce(sum(length(content)), 0) FROM originals WHERE project_id = ?
                   UNION ALL SELECT coalesce(sum(length(cast(record AS BLOB))), 0)
                             FROM record_history WHERE project_id = ?""",
                (project["id"], project["id"], project["id"]),
            ))
        if disk.free < limits.get("disk_free_min", 0):
            warnings.append("Free space is below the project disk threshold.")
        if limits.get("database_max") and data_bytes > limits["database_max"]:
            warnings.append("The memory database exceeds the configured size warning threshold.")
        if limits.get("rss_max") and peak_rss is not None and peak_rss > limits["rss_max"]:
            warnings.append("Process peak memory exceeds the configured threshold.")
        return {"cpu_count": os.cpu_count(), "disk_total_bytes": disk.total, "disk_free_bytes": disk.free,
                "process_peak_rss_bytes": peak_rss, "database_bytes": data_bytes,
                "project_payload_bytes_estimated": project_bytes, "context": Context(self.store).status(selector),
                "limits": limits, "warnings": warnings}
