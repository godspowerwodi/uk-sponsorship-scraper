from .greenhouse import fetch_greenhouse
from .lever import fetch_lever
from .ashby import fetch_ashby
from .smartrecruiters import fetch_smartrecruiters
from .workable import fetch_workable
from .rippling import fetch_rippling
from .tracjobs import fetch_tracjobs
from .jobs_ac_uk import fetch_jobs_ac_uk
from .moj_justice import fetch_moj_justice
from .dwp_digital import fetch_dwp_digital

TENANT_SCRAPERS = [
    fetch_greenhouse,
    fetch_lever,
    fetch_ashby,
    fetch_smartrecruiters,
    fetch_rippling,
]
CENTRALIZED_SCRAPERS = [fetch_tracjobs, fetch_jobs_ac_uk, fetch_moj_justice, fetch_dwp_digital]
ALL_SCRAPERS = TENANT_SCRAPERS + [fetch_workable] + CENTRALIZED_SCRAPERS
