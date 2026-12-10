from .greenhouse import fetch_greenhouse
from .lever import fetch_lever
from .ashby import fetch_ashby
from .smartrecruiters import fetch_smartrecruiters
from .workable import fetch_workable
from .rippling import fetch_rippling
from .tracjobs import fetch_tracjobs
from .jobs_ac_uk import fetch_jobs_ac_uk

TENANT_SCRAPERS = [
    fetch_greenhouse,
    fetch_lever,
    fetch_ashby,
    fetch_smartrecruiters,
    fetch_rippling,
]
CENTRALIZED_SCRAPERS = [fetch_tracjobs, fetch_jobs_ac_uk]
ALL_SCRAPERS = TENANT_SCRAPERS + [fetch_workable] + CENTRALIZED_SCRAPERS
